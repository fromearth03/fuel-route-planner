import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "planner.settings")
application = get_wsgi_application()

from planner.corridor import NoStations, station_index
from planner.locations import gazetteer, us_boundaries

gazetteer()
us_boundaries()
try:
    station_index()
except NoStations:
    # A server started before setup can pick up the initial import on request.
    pass
