from django.urls import path


def build_patterns():
    return [path("dynamic/", dynamic_view)]


urlpatterns = build_patterns()
