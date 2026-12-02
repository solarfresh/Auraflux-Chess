from django.urls import path
from repositories.views import RepositoryFileDetailView, RepositoryFileView

urlpatterns = [
    path('<str:repository_id>/files/', RepositoryFileView.as_view(), name='repository-files'),
    path('<str:repository_id>/files/<str:file_id>/', RepositoryFileDetailView.as_view(), name='repository-file-detail'),
]
