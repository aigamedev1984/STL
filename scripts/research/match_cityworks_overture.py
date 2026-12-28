"""Aggregate-only spatial comparison of CityWorks polygons with Overture parents."""
from __future__ import annotations
import argparse, json, math, statistics
from collections import Counter
from pathlib import Path

from pyproj import Transformer
from shapely import transform as shapely_transform
from shapely.geometry import Polygon, MultiPolygon, shape
from shapely.strtree import STRtree

try:
    from .inspect_city_buildings import AOI, URL, request_json, CityServiceError
except ImportError:
    from inspect_city_buildings import AOI, URL, request_json, CityServiceError


def signed_area(ring):
    return sum((a[0]*b[1]-b[0]*a[1]) for a,b in zip(ring,ring[1:]))/2.0


def esri_polygon(geometry):
    rings=geometry.get("rings") if isinstance(geometry,dict) else None
    if not isinstance(rings,list) or not rings:
        raise ValueError("City feature has no polygon rings")
    shells=[ring for ring in rings if signed_area(ring)<0]
    holes=[ring for ring in rings if signed_area(ring)>0]
    if not shells:
        raise ValueError("ArcGIS polygon has no clockwise exterior ring")
    shell_polys=[Polygon(ring) for ring in shells]
    assigned={i:[] for i in range(len(shells))}
    for hole in holes:
        point=Polygon(hole).representative_point()
        candidates=[i for i,poly in enumerate(shell_polys) if poly.contains(point)]
        if not candidates:
            raise ValueError("ArcGIS interior ring is not contained by an exterior ring")
        owner=min(candidates,key=lambda i:shell_polys[i].area)
        assigned[owner].append(hole)
    polygons=[Polygon(shells[i],assigned[i]) for i in range(len(shells))]
    result=polygons[0] if len(polygons)==1 else MultiPolygon(polygons)
    if result.is_empty or not result.is_valid or result.area<=0:
        raise ValueError("City polygon is empty or invalid; no repair is performed")
    return result


def numeric_summary(values):
    v=sorted(values)
    if not v: return None
    def q(p):
        x=(len(v)-1)*p; lo=math.floor(x); hi=math.ceil(x)
        return v[lo] if lo==hi else v[lo]+(v[hi]-v[lo])*(x-lo)
    return {"count":len(v),"min":v[0],"p10":q(.1),"median":statistics.median(v),"p90":q(.9),"max":v[-1]}


def fetch_city_features(max_features=5000,page_size=500):
    metadata=request_json(URL,{"f":"json"})
    oid=metadata.get("objectIdField") or metadata.get("objectIdFieldName")
    if not oid:
        oid=next((f.get("name") for f in metadata.get("fields",[]) if f.get("type")=="esriFieldTypeOID"),None)
    if not oid: raise CityServiceError("Missing ArcGIS object ID field")
    records=[]; offset=0
    while len(records)<max_features:
        count=min(page_size,max_features-len(records))
        params={"f":"json","where":"1=1","geometry":json.dumps(AOI,separators=(",",":")),
          "geometryType":"esriGeometryEnvelope","inSR":"4326","spatialRel":"esriSpatialRelIntersects",
          "outSR":"6344","outFields":"BLDGHEIGHT,Boundary_T","returnGeometry":"true",
          "resultOffset":str(offset),"resultRecordCount":str(count),"orderByFields":oid+" ASC"}
        page=request_json(URL+"/query",params); batch=page.get("features")
        if not isinstance(batch,list): raise CityServiceError("City query omitted feature list")
        if not batch: break
        records.extend(batch); offset+=len(batch)
        if len(batch)<count or not page.get("exceededTransferLimit",False): break
    return records


def compare_features(city_records,overture_features,minimum_iou=0.5,height_iou=0.8,height_iou_thresholds=(0.8,0.85,0.9,0.95)):
    transformer=Transformer.from_crs("EPSG:4326","EPSG:6344",always_xy=True)
    city_items=[]
    for row in city_records:
        attrs=row.get("attributes",{})
        if attrs.get("Boundary_T")!="Existing": continue
        try: geom=esri_polygon(row.get("geometry"))
        except (ValueError,TypeError): continue
        raw=attrs.get("BLDGHEIGHT")
        height=float(raw) if isinstance(raw,(int,float)) and not isinstance(raw,bool) and math.isfinite(float(raw)) and raw>0 else None
        city_items.append((geom,height))
    overture_geoms=[]; overture_heights=[]
    for feature in overture_features:
        geom=shape(feature["geometry"])
        geom=shapely_transform(geom,transformer.transform,interleaved=False)
        if geom.is_empty or not geom.is_valid or geom.area<=0: continue
        raw=(feature.get("properties") or {}).get("height_m")
        height=float(raw) if isinstance(raw,(int,float)) and not isinstance(raw,bool) and math.isfinite(float(raw)) and raw>0 else None
        overture_geoms.append(geom); overture_heights.append(height)
    if not city_items or not overture_geoms:
        raise ValueError("Both datasets must contain valid existing polygon features")
    tree=STRtree(overture_geoms)
    candidates={}
    for ci,(city_geom,_) in enumerate(city_items):
        hits=[]
        for oi in tree.query(city_geom):
            oi=int(oi); other=overture_geoms[oi]
            if not city_geom.intersects(other): continue
            intersection=city_geom.intersection(other).area
            union=city_geom.area+other.area-intersection
            iou=intersection/union if union>0 else 0.0
            if iou>=minimum_iou: hits.append((oi,iou))
        candidates[ci]=hits
    reverse=Counter(oi for hits in candidates.values() for oi,_ in hits)
    one_to_one=[]; ambiguous_city=0; unmatched_city=0
    candidate_overture={oi for hits in candidates.values() for oi,_ in hits}
    for ci,hits in candidates.items():
        if not hits:
            unmatched_city+=1
        elif len(hits)>1 or any(reverse[oi]>1 for oi,_ in hits):
            ambiguous_city+=1
        else:
            one_to_one.append((ci,hits[0][0],hits[0][1]))
    matched_overture={oi for _,oi,_ in one_to_one}
    ious=[iou for _,_,iou in one_to_one]
    matched_city_height_count=sum(city_items[ci][1] is not None for ci,_,_ in one_to_one)
    matched_overture_height_count=sum(overture_heights[oi] is not None for _,oi,_ in one_to_one)
    both_height=city_only_height=overture_only_height=neither_height=0
    for ci,oi,_ in one_to_one:
        has_city=city_items[ci][1] is not None
        has_overture=overture_heights[oi] is not None
        if has_city and has_overture: both_height+=1
        elif has_city: city_only_height+=1
        elif has_overture: overture_only_height+=1
        else: neither_height+=1
    thresholds=sorted(set(float(value) for value in height_iou_thresholds) | {float(height_iou)})
    if any(not math.isfinite(value) or value < minimum_iou or value > 1.0 for value in thresholds):
        raise ValueError("height IoU thresholds must be finite and within [minimum_iou, 1]")
    ratios_by_threshold={}
    for threshold in thresholds:
        ratios=[]
        for ci,oi,iou in one_to_one:
            city_height=city_items[ci][1]; overture_height=overture_heights[oi]
            if iou>=threshold and city_height is not None and overture_height is not None:
                ratios.append(city_height/overture_height)
        ratios_by_threshold[f"{threshold:.2f}"]={
            "minimumIntersectionOverUnion":threshold,
            "pairCount":len(ratios),
            "cityRawUnitsPerOvertureMetre":numeric_summary(ratios),
        }
    ratios= [city_items[ci][1]/overture_heights[oi] for ci,oi,iou in one_to_one
             if iou>=height_iou and city_items[ci][1] is not None and overture_heights[oi] is not None]
    return {
      "matching":{"minimumIntersectionOverUnion":minimum_iou,"heightScaleDiagnosticMinimumIoU":height_iou,
        "cityExistingPolygonCount":len(city_items),"overtureParentPolygonCount":len(overture_geoms),
        "oneToOneMatches":len(one_to_one),"ambiguousCityPolygons":ambiguous_city,
        "cityExistingWithHeightCount":sum(height is not None for _,height in city_items),
        "oneToOneCityFeaturesWithHeightCount":matched_city_height_count,
        "oneToOneOvertureFeaturesWithHeightCount":matched_overture_height_count,
        "oneToOneBothSourcesHaveHeightCount":both_height,"oneToOneCityOnlyHeightCount":city_only_height,
        "oneToOneOvertureOnlyHeightCount":overture_only_height,"oneToOneNeitherSourceHasHeightCount":neither_height,
        "unmatchedCityPolygons":unmatched_city,"overturePolygonsInOneToOneMatches":len(matched_overture),
        "overturePolygonsWithAnyCandidate":len(candidate_overture),
        "overturePolygonsWithoutAnyCandidate":len(overture_geoms)-len(candidate_overture),
        "oneToOneIoU":numeric_summary(ious),"heightScaleRatioCityRawUnitsPerOvertureMetre":numeric_summary(ratios),
        "heightScaleDiagnosticPairCount":len(ratios),
        "heightScaleDiagnosticsByMinimumIoU":ratios_by_threshold},
      "interpretation":{"geometryMatchingIsIndependentAccuracyValidation":False,
        "heightScaleRatioEstablishesCityUnits":False,"productionEligible":False,
        "note":"Spatial correspondence and unit-scale diagnostic only. Overture has mixed provenance and may share OSM lineage; no City records, IDs, attributes, or geometries are emitted."}
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overture-geojson",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--max-features",type=int,default=5000)
    args=parser.parse_args()
    city=fetch_city_features(args.max_features)
    overture=json.loads(args.overture_geojson.read_text(encoding="utf-8"))
    result={"reportSchemaVersion":"1.0.0","citySource":{"service":"CITYWORKS/CW_PRINT","layerId":3,
      "aoiWgs84":AOI,"queryLimit":args.max_features,"returnedFeatureCount":len(city)},
      **compare_features(city,overture.get("features",[]))}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(result,sort_keys=True))
if __name__=="__main__": main()
