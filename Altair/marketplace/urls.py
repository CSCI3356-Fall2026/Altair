from django.urls import path

from . import views

app_name = "marketplace"

urlpatterns = [
    path("", views.listing_list, name="list"),
    path("mine/", views.my_listings, name="mine"),
    path("new/", views.listing_create, name="create"),
    path("<int:pk>/", views.listing_detail, name="detail"),
    path("<int:pk>/edit/", views.listing_edit, name="edit"),
    path("<int:pk>/delete/", views.listing_delete, name="delete"),
    path("<int:pk>/reserve/", views.listing_reserve, name="reserve"),
    path("<int:pk>/release/", views.listing_release, name="release"),
    path("<int:pk>/confirm/", views.listing_confirm, name="confirm"),
    path("<int:pk>/rate/", views.listing_rate, name="rate"),
    path("<int:pk>/message/", views.listing_message, name="message"),
    path("<int:pk>/report/", views.report_listing, name="report_listing"),
    path("report/student/<int:user_id>/", views.report_user, name="report_user"),
    path("inquiries/<int:inquiry_id>/close/", views.close_inquiry, name="close_inquiry"),
]
