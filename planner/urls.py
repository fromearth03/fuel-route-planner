from django.urls import path

from . import views

urlpatterns = [
    path("api/route/", views.route, name="route"),
    path("map/<uuid:map_id>/", views.route_map, name="route-map"),
]
