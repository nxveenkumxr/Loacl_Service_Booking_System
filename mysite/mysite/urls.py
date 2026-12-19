from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("home.urls")),
]

handler403 = "home.views.custom_403"
handler404 = "home.views.custom_404"
handler500 = "home.views.custom_500"
