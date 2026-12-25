"""
URL configuration for schoolapp project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from tutor.views import (
    EventsView,
    IndexView,
    LearningView,
    parents_portal,
    StudentTermReportView,
    TermReportIndexView,
    add_staff,
    add_staff_assignment,
    add_staff_details,
    add_staff_role,
    add_student,
    add_student_details,
    director_of_studies_dashboard,
    management_record_edit,
    management_record_delete,
    management_records,
    staff_exam_marks,
    student_report_wizard,
    staff_login,
    staff_portal,
    staff_signup,
)

urlpatterns = [
    path('', IndexView.as_view(), name='school'),
    path('learning/', LearningView.as_view(), name='learning'),
    path('events/', EventsView.as_view(), name='events'),
    path('staff/login/', staff_login, name='staff_login'),
    path('staff/signup/', staff_signup, name='staff_signup'),
    path('staff/logout/', auth_views.LogoutView.as_view(next_page='staff_login'), name='staff_logout'),
    path('staff/', staff_portal, name='staff_portal'),
    path('staff/director/', director_of_studies_dashboard, name='director'),
    path('staff/add/', add_staff, name='staff_add'),
    path('staff/add/role/', add_staff_role, name='staff_add_role'),
    path('staff/add/assignment/', add_staff_assignment, name='staff_add_assignment'),
    path('staff/add/details/', add_staff_details, name='staff_add_details'),
    path('staff/add/student/', add_student, name='student_add'),
    path('staff/add/student/<int:guardian_id>/', add_student_details, name='student_add_details'),
    path('staff/manage/<str:section>/', management_records, name='staff_manage'),
    path('staff/manage/<str:section>/<int:object_id>/delete/', management_record_delete, name='staff_manage_delete'),
    path('staff/manage/<str:section>/new/', management_record_edit, name='staff_manage_new'),
    path('staff/manage/<str:section>/<int:object_id>/edit/', management_record_edit, name='staff_manage_edit'),
    path('staff/exams/<int:exam_id>/subjects/<int:subject_id>/marks/', staff_exam_marks, name='staff_marks'),
    path('parents/login/', auth_views.LoginView.as_view(
        template_name='tutor/parent_login.html',
        next_page='parents_portal',
    ), name='parent_login'),
    path('parents/logout/', auth_views.LogoutView.as_view(next_page='parent_login'), name='parent_logout'),
    path('parents/', parents_portal, name='parents_portal'),
    path('reports/', TermReportIndexView.as_view(), name='reports'),
    path('reports/student/<int:student_id>/term/<int:term_id>/', StudentTermReportView.as_view(), name='student_term_report'),
    path('staff/reports/wizard/', student_report_wizard, name='student_report_wizard'),
    path('admin/', admin.site.urls),
]
