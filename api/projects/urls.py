from django.urls import path
from projects.views import ProjectDetailAPIView, ProjectListAPIView

urlpatterns = [
    path('', ProjectListAPIView.as_view(), name='project-list-create'),
    path('<uuid:pk>/', ProjectDetailAPIView.as_view(), name='project-detail'),
]
