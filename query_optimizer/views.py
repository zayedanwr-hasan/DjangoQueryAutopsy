from rest_framework import generics
from rest_framework.response import Response
from django.apps import apps
from django.db import connection
from django.db.models import ForeignKey, OneToOneField, ManyToManyField
from rest_framework.serializers import ModelSerializer
import time

class SmartQueryAnalyzerView(generics.GenericAPIView):
    """
    Final smart analyzer:
    - auto-detect app module (where this view lives)
    - sample with ?limit=N
    - build select_related/prefetch_related automatically
    - measure "real" queries by forcing relation access per object
    - optional debug SQL: ?debug_sql=1 returns sample queries
    """

    APP_NAME = __name__.split('.')[0]
    DEFAULT_LIMIT = 300
    SQL_DEBUG_LIMIT = 20  # how many SQLs to include when debug_sql=1

    def _make_temp_serializer(self, Model):
        class TempSerializer(ModelSerializer):
            class Meta:
                model = Model
                fields = '__all__'
        return TempSerializer

    def _force_touch_relations(self, obj, fk_names, m2m_names):
        """
        Access relations to force DB work:
        - For FK/OneToOne: getattr(obj, fk)
        - For M2M / reverse: list(getattr(obj, name).all())
        Wrap in try/except to be safe.
        """
        for fk in fk_names:
            try:
                _ = getattr(obj, fk)
            except Exception:
                pass
        for mn in m2m_names:
            try:
                rel_qs = getattr(obj, mn)
                # .all() will be prefetched if prefetch_related used
                list(rel_qs.all())
            except Exception:
                pass

    def _measure_real(self, qs, serializer_class, fk_names, m2m_names):
        """
        Measure number of queries and time while iterating the queryset
        and accessing related fields to simulate real rendering.
        Returns: (num_queries, elapsed_ms, sample_rows, sql_log_snapshot)
        """
        connection.queries.clear()
        start = time.perf_counter()

        sample_rows = []
        ser = serializer_class(qs, many=True)  # build serializer
        # iterate objects to force ORM evaluation and relation access
        # prefer using qs.iterator() to avoid caching too much in memory
        for i, obj in enumerate(qs):
            # touch relations to trigger select/prefetch behavior
            self._force_touch_relations(obj, fk_names, m2m_names)
            # collect a tiny sample via serializer (serialize single obj)
            try:
                # use serializer to produce JSON-like dict for sample
                single_ser = serializer_class([obj], many=True)
                # force evaluation
                sdata = single_ser.data[0]
            except Exception:
                # fallback simpler representation
                sdata = {"pk": getattr(obj, "pk", None)}
            if len(sample_rows) < 5:
                sample_rows.append(sdata)

        elapsed = int((time.perf_counter() - start) * 1000)
        sqls = list(connection.queries)[:self.SQL_DEBUG_LIMIT]
        num_q = len(connection.queries)
        connection.queries.clear()
        return num_q, elapsed, sample_rows, sqls

    def get(self, request, *args, **kwargs):
        model_name = request.GET.get('model')
        debug_sql = request.GET.get('debug_sql') in ('1', 'true', 'True')
        try:
            limit = max(1, int(request.GET.get('limit', self.DEFAULT_LIMIT)))
        except Exception:
            limit = self.DEFAULT_LIMIT

        # determine models to analyze
        if model_name:
            try:
                models_to_analyze = [apps.get_model(self.APP_NAME, model_name)]
            except LookupError:
                return Response({"error": f"Model '{model_name}' not found in app '{self.APP_NAME}'."}, status=400)
        else:
            models_to_analyze = list(apps.get_app_config(self.APP_NAME).get_models())

        results = {}

        for Model in models_to_analyze:
            TempSer = self._make_temp_serializer(Model)

            # baseline queryset (sampled)
            qs_raw = Model.objects.all()[:limit]

            # Determine relation field names from _meta
            fk_names = []
            m2m_names = []
            for f in Model._meta.get_fields():
                # Skip auto created reverse fields unless explicit M2M
                if isinstance(f, (ForeignKey, OneToOneField)):
                    fk_names.append(f.name)
                elif isinstance(f, ManyToManyField):
                    m2m_names.append(f.name)

            # Measure baseline **while touching relations** to reveal N+1
            raw_qc, raw_time, raw_sample, raw_sqls = self._measure_real(qs_raw, TempSer, fk_names, m2m_names)

            # Build optimized queryset:
            qs_opt = Model.objects.all()
            snippet_parts = []
            suggestions = {"relations": [], "indexes": []}

            if fk_names:
                qs_opt = qs_opt.select_related(*fk_names)
                snippet_parts.append(f"select_related({', '.join(repr(s) for s in fk_names)})")
                suggestions["relations"].append(f"Use select_related({', '.join(repr(s) for s in fk_names)})")
            if m2m_names:
                qs_opt = qs_opt.prefetch_related(*m2m_names)
                snippet_parts.append(f"prefetch_related({', '.join(repr(s) for s in m2m_names)})")
                suggestions["relations"].append(f"Use prefetch_related({', '.join(repr(s) for s in m2m_names)})")

            qs_opt = qs_opt[:limit]

            # suggest index on email if exists and filtered frequently (heuristic)
            if hasattr(Model, '_meta'):
                if hasattr(Model, 'email'):
                    # cheap existence check
                    try:
                        if Model.objects.filter(email="test@example.com").exists():
                            col = getattr(Model._meta.get_field('email'), 'column', 'email')
                            tbl = Model._meta.db_table
                            idx = f"{tbl}_{col}_idx"
                            suggestions["indexes"].append(f"Consider adding INDEX on '{col}'")
                            snippet_parts.append(f"# CREATE INDEX CONCURRENTLY IF NOT EXISTS {idx} ON {tbl}({col});")
                    except Exception:
                        pass

            # Measure optimized while touching relations (same logic)
            opt_qc, opt_time, opt_sample, opt_sqls = self._measure_real(qs_opt, TempSer, fk_names, m2m_names)

            result = {
                "performance_comparison": {
                    "before": {"num_queries": raw_qc, "elapsed_ms": raw_time},
                    "after": {"num_queries": opt_qc, "elapsed_ms": opt_time},
                    "improvement": {
                        "queries_reduced": raw_qc - opt_qc,
                        "time_saved_ms": raw_time - opt_time
                    }
                },
                "n_plus_one_detected": raw_qc > (1 + (len(fk_names) or 0)),  # heuristic
                "suggestions": suggestions,
                "snippet": "qs = Model.objects." + (". ".join(snippet_parts) if snippet_parts else "all()"),
                "sample_data": {"before": raw_sample, "after": opt_sample}
            }

            if debug_sql:
                result["debug_sql"] = {
                    "raw_sql": raw_sqls,
                    "opt_sql": opt_sqls
                }

            results[Model.__name__] = result

        return Response(results)
