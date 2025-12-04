from django.urls import path
from .views import SmartQueryAnalyzerView

urlpatterns = [
    path("smart-analyze/", SmartQueryAnalyzerView.as_view(), name="smart-analyze"),
]
