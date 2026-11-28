from django.urls import include as mount
from django.urls import path as route
from django.urls import re_path as regex_route

from first import Duplicate as ViewAlias
from second import Duplicate as ViewAlias
from views import ItemView, index as aliased_index

urlpatterns = [
    route("", aliased_index, name="home"),
    regex_route("^items/$", ItemView.as_view(), name="items"),
    route("api/", mount("api_urls")),
    route("missing/", missing_view),
    route("ambiguous/", ViewAlias),
]
