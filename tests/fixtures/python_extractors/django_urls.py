from django.urls import path, re_path
from . import views

urlpatterns = [
    path("users/", views.list_users),
    path("users/<int:id>/", views.get_user),
    re_path("orders/.*", views.order_handler),
]
