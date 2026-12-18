# -*- coding: utf-8 -*-

from django.urls import re_path

from .. import views

urlpatterns = [
    re_path(r"^new/$", views.NewCaseView.as_view(), name="testcases-new"),
    re_path(r"^next-code/$", views.NextCaseCodeView.as_view(), name="testcases-next-code"),
    re_path(r"^register-application/$", views.RegisterApplicationView.as_view(), name="testcases-register-app"),
    re_path(r"^search/$", views.TestCaseSearchView.as_view(), name="testcases-search"),
    re_path(r"^bulk-delete/$", views.BulkDeleteTestCasesView.as_view(), name="testcases-bulk-delete"),
    re_path(
        r"^bulk-assign-tester/$",
        views.BulkAssignDefaultTesterView.as_view(),
        name="testcases-bulk-assign-tester",
    ),
    re_path(r"^clone/$", views.CloneTestCaseView.as_view(), name="testcases-clone"),
]
