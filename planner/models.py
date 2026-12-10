from django.db import models


class Station(models.Model):
    stop_id = models.PositiveIntegerField(primary_key=True)
    name = models.CharField(max_length=160)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    price = models.DecimalField(max_digits=12, decimal_places=8)
    latitude = models.FloatField()
    longitude = models.FloatField()
