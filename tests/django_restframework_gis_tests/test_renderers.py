from xml.etree import ElementTree

from django.test import TestCase
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from rest_framework_gis.renderers import KMLRenderer

from .models import Location
from .serializers import LocationGeoFeatureBboxSerializer

NS = {"kml": "http://www.opengis.net/kml/2.2"}


def _extended_data(element):
    return {
        data.get("name"): data.find("kml:value", NS).text
        for data in element.findall("kml:ExtendedData/kml:Data", NS)
    }


class TestKMLRenderer(TestCase):
    def test_list(self):
        Location.objects.create(
            id=1, name="l1", slug="l1", geometry="POINT (13.0078125 42.4234565)"
        )
        Location.objects.create(
            id=2, name="l2", slug="l2", geometry="POINT (12.0078125 43.4234565)"
        )
        url = reverse("api_kml_location_list")
        with self.assertNumQueries(2):
            response = self.client.get(f"{url}?format=kml&page_size=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.google-earth.kml+xml; charset=utf-8",
        )
        document = ElementTree.fromstring(response.content).find("kml:Document", NS)
        self.assertEqual(
            _extended_data(document),
            {
                "count": "2",
                "next": f"http://testserver{url}?format=kml&page=2&page_size=1",
                "previous": None,
            },
        )
        placemarks = document.findall("kml:Placemark", NS)
        self.assertEqual(len(placemarks), 1)
        placemark = placemarks[0]
        self.assertEqual(placemark.get("id"), "feature-1")
        self.assertEqual(placemark.find("kml:name", NS).text, "l1")
        properties = _extended_data(placemark)
        self.assertEqual(properties["name"], "l1")
        self.assertEqual(properties["fancy_name"], "Kool l1")
        self.assertNotIn("geometry", properties)
        coordinates = placemark.find("kml:Point/kml:coordinates", NS).text
        self.assertEqual(coordinates.split(",")[:2], ["13.0078125", "42.4234565"])

    def test_render(self):
        point = {"type": "Point", "coordinates": [10.0, 20.0]}

        def render(data):
            content = KMLRenderer().render(data)
            return ElementTree.fromstring(content).find("kml:Document", NS)

        with self.subTest("single feature"):
            document = render(
                {"id": 7, "type": "Feature", "geometry": point, "properties": {}}
            )
            placemark = document.find("kml:Placemark", NS)
            self.assertEqual(placemark.get("id"), "feature-7")
            self.assertIsNone(placemark.find("kml:name", NS))
            self.assertIsNone(placemark.find("kml:ExtendedData", NS))
            self.assertIsNotNone(placemark.find("kml:Point", NS))
            self.assertIsNone(document.find("kml:ExtendedData", NS))

        with self.subTest("single feature with an automatic bounding box"):
            location = Location(id=7, name="Park", geometry="POINT (10 20)")
            feature = LocationGeoFeatureBboxSerializer(location).data
            feature["source"] = "survey"
            document = render(feature)
            self.assertEqual(
                _extended_data(document),
                {"bbox": "[10.0, 20.0, 10.0, 20.0]", "source": "survey"},
            )

        with self.subTest("string IDs"):
            ids = ["site-1", "site:1", "site 1"]
            document = render(
                {
                    "type": "FeatureCollection",
                    "features": [{"type": "Feature", "id": value} for value in ids],
                }
            )
            placemarks = document.findall("kml:Placemark", NS)
            self.assertEqual(len({p.get("id") for p in placemarks}), len(ids))
            for placemark in placemarks:
                self.assertRegex(placemark.get("id"), r"^[A-Za-z_][A-Za-z0-9_.-]*$")

        with self.subTest("null and empty geometries"):
            document = render(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {"type": "Feature", "geometry": None, "properties": {}},
                        {
                            "type": "Feature",
                            "geometry": {"type": "Point", "coordinates": []},
                            "properties": {},
                        },
                    ],
                }
            )
            placemarks = document.findall("kml:Placemark", NS)
            self.assertEqual(len(placemarks), 2)
            for placemark in placemarks:
                self.assertEqual(len(placemark), 0, "placemark should be empty")

        with self.subTest("property values"):
            document = render(
                {
                    "type": "Feature",
                    "geometry": point,
                    "properties": {
                        "name": "<a & b>",
                        "tags": ["x", "y"],
                        "nested": {"k": 1},
                        "missing": None,
                    },
                }
            )
            placemark = document.find("kml:Placemark", NS)
            self.assertEqual(placemark.find("kml:name", NS).text, "<a & b>")
            self.assertEqual(
                _extended_data(placemark),
                {
                    "name": "<a & b>",
                    "tags": '["x", "y"]',
                    "nested": '{"k": 1}',
                    "missing": None,
                },
            )

        with self.subTest("error response"):
            document = render({"detail": "Not found."})
            self.assertEqual(_extended_data(document), {"detail": "Not found."})
            self.assertEqual(document.findall("kml:Placemark", NS), [])

        with self.subTest("list of validation errors"):
            errors = ValidationError(["Invalid location.", "Missing name."])
            document = render(errors.detail)
            self.assertEqual(
                _extended_data(document),
                {"detail": '["Invalid location.", "Missing name."]'},
            )
            self.assertEqual(document.findall("kml:Placemark", NS), [])
