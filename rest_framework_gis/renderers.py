import json
import re
from xml.etree import ElementTree

from django.contrib.gis.geos import GEOSGeometry
from rest_framework.renderers import BaseRenderer

KML_NAMESPACE = "http://www.opengis.net/kml/2.2"


class KMLRenderer(BaseRenderer):
    """
    Renders the GeoJSON output of ``GeoFeatureModelSerializer`` as KML.

    Features become ``Placemark`` elements with XML-safe IDs derived from
    feature IDs. The ``name_field`` property becomes the ``name`` and all
    properties are kept in ``ExtendedData``. Unmapped top-level keys such
    as ``bbox`` and pagination links are kept in the ``ExtendedData`` of
    the ``Document``.
    """

    media_type = "application/vnd.google-earth.kml+xml"
    format = "kml"
    charset = "utf-8"
    name_field = "name"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        document = ElementTree.Element("Document")
        if data is None:
            data = {}
        elif isinstance(data, list):
            data = {"detail": data}
        if data.get("type") == "Feature":
            features = [data]
            mapped = ("type", "id", "geometry", "properties")
        else:
            features = data.get("features", [])
            mapped = ("type", "features")
        self._add_extended_data(
            document, {k: v for k, v in data.items() if k not in mapped}
        )
        for feature in features:
            document.append(self._placemark(feature))
        root = ElementTree.Element("kml", xmlns=KML_NAMESPACE)
        root.append(document)
        return ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)

    def _placemark(self, feature):
        placemark = ElementTree.Element("Placemark")
        if feature.get("id") is not None:
            feature_id = str(feature["id"])
            if re.fullmatch(r"[A-Za-z0-9_.-]*", feature_id):
                placemark.set("id", f"feature-{feature_id}")
            else:
                placemark.set("id", f"encoded-{feature_id.encode().hex()}")
        properties = feature.get("properties") or {}
        if properties.get(self.name_field) is not None:
            name = ElementTree.SubElement(placemark, "name")
            name.text = str(properties[self.name_field])
        self._add_extended_data(placemark, properties)
        geometry = feature.get("geometry")
        # empty geometries (eg: "POINT EMPTY") have no KML representation
        if geometry and (geometry.get("coordinates") or geometry.get("geometries")):
            kml = GEOSGeometry(json.dumps(geometry)).kml
            placemark.append(ElementTree.fromstring(kml))
        return placemark

    def _add_extended_data(self, parent, values):
        if not values:
            return
        extended_data = ElementTree.SubElement(parent, "ExtendedData")
        for key, value in values.items():
            data = ElementTree.SubElement(extended_data, "Data", name=str(key))
            element = ElementTree.SubElement(data, "value")
            if isinstance(value, (dict, list, tuple)):
                element.text = json.dumps(value)
            elif value is not None:
                element.text = str(value)
