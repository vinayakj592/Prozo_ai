from django.urls import path

from . import views

urlpatterns = [
    path("", views.index),
    path("case1/", views.case1),
    path("case2/", views.case2),
    path("case3/", views.case3),

    path("api/case1/jobs", views.case1_create),
    path("api/case2/jobs", views.case2_create),
    path("api/case3/jobs", views.case3_create),
    path("api/case3/jobs/<str:job_id>/digest", views.case3_digest_preview),
    path("api/case3/jobs/<str:job_id>/send-digest", views.case3_send_digest),

    path("api/jobs/<str:job_id>", views.job_status),
    path("api/jobs/<str:job_id>/download/<str:filename>", views.job_download),
]
