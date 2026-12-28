#!/usr/bin/env python3
"""Aggregate-only comparison of CityWorks heights with 2017 LiDAR roof candidates."""
from __future__ import annotations
import argparse, json, math, statistics
from collections import Counter
from pathlib import Path
from pyproj import Transformer
from shapely import transform as shapely_transform
from shapely.geometry import shape
from shapely.strtree import STRtree
try:
    from .inspect_city_buildings import AOI
    from .match_cityworks_overture import esri_polygon, fetch_city_features
except ImportError:
    from inspect_city_buildings import AOI
    from match_cityworks_overture import esri_polygon, fetch_city_features

def numeric_summary(values):
    clean = sorted(float(value) for value in values if value is not None and math.isfinite(float(value)))
    if not clean: return None
    def q(p):
        x=(len(clean)-1)*p; lo=math.floor(x); hi=math.ceil(x)
        return clean[lo] if lo==hi else clean[lo]+(clean[hi]-clean[lo])*(x-lo)
    return {"count":len(clean),"min":clean[0],"p10":q(.1),"median":statistics.median(clean),"p90":q(.9),"max":clean[-1]}

def load_parent_lidar_audit(report):
    audit=report.get("footprintAudit")
    if not isinstance(audit,list): raise ValueError("LiDAR candidate report is missing footprintAudit")
    result={}
    for item in audit:
        if item.get("featureType")!="building" or item.get("featureId") is None: continue
        feature_id=str(item["featureId"])
        if feature_id in result: raise ValueError("LiDAR audit contains duplicate parent feature IDs")
        result[feature_id]=item
    return result

def compare_cityworks_to_lidar(city_records,overture_features,lidar_audit,minimum_match_iou=0.5,iou_thresholds=(0.8,0.9,0.95),ground_point_thresholds=(20,50)):
    if not 0<=minimum_match_iou<=1: raise ValueError("minimum_match_iou must be between zero and one")
    thresholds=sorted(set(float(v) for v in iou_thresholds))
    if any(not math.isfinite(v) or v<minimum_match_iou or v>1 for v in thresholds):
        raise ValueError("IoU thresholds must be finite and within [minimum_match_iou, 1]")
    point_thresholds=sorted(set(int(v) for v in ground_point_thresholds))
    if not point_thresholds or any(v<1 for v in point_thresholds):
        raise ValueError("ground point thresholds must be positive integers")
    transformer=Transformer.from_crs("EPSG:4326","EPSG:6344",always_xy=True)
    city_items=[]
    for row in city_records:
        attrs=row.get("attributes") or {}
        if attrs.get("Boundary_T")!="Existing": continue
        try: geom=esri_polygon(row.get("geometry"))
        except (TypeError,ValueError): continue
        raw=attrs.get("BLDGHEIGHT")
        height=float(raw) if isinstance(raw,(int,float)) and not isinstance(raw,bool) and math.isfinite(float(raw)) and float(raw)>0 else None
        city_items.append((geom,height))
    overture_items=[]
    for feature in overture_features:
        feature_id=feature.get("id"); geometry=feature.get("geometry")
        if not isinstance(feature_id,str) or not isinstance(geometry,dict): continue
        projected=shapely_transform(shape(geometry),transformer.transform,interleaved=False)
        if projected.is_empty or not projected.is_valid or projected.area<=0: continue
        overture_items.append((feature_id,projected))
    if not city_items or not overture_items: raise ValueError("Both inputs must contain valid polygons")
    tree=STRtree([item[1] for item in overture_items])
    candidates={}; reverse=Counter()
    for ci,(city_geom,_height) in enumerate(city_items):
        hits=[]
        for oi in tree.query(city_geom):
            oi=int(oi); other=overture_items[oi][1]
            if not city_geom.intersects(other): continue
            inter=city_geom.intersection(other).area; union=city_geom.area+other.area-inter
            iou=inter/union if union>0 else 0.0
            if iou>=minimum_match_iou: hits.append((oi,iou)); reverse[oi]+=1
        candidates[ci]=hits
    pairs=[]; ambiguous=unmatched=0
    for ci,hits in candidates.items():
        if not hits: unmatched+=1
        elif len(hits)>1 or any(reverse[oi]>1 for oi,_ in hits): ambiguous+=1
        else:
            oi,iou=hits[0]
            pairs.append({"cityHeight":city_items[ci][1],"iou":iou,"lidar":lidar_audit.get(overture_items[oi][0])})
    diagnostics={}
    for iou_threshold in thresholds:
        matched=[p for p in pairs if p["iou"]>=iou_threshold]
        for point_threshold in point_thresholds:
            eligible=[]
            for pair in matched:
                lidar=pair["lidar"]
                if not lidar: continue
                referenced=int(lidar.get("groundReferencedPointCount") or 0)
                positive=int(lidar.get("positiveAboveGroundPointCount") or 0)
                p95=lidar.get("heightAboveGroundP95Meters")
                if pair["cityHeight"] is not None and referenced>=point_threshold and positive>=point_threshold and isinstance(p95,(int,float)) and math.isfinite(float(p95)) and float(p95)>0:
                    eligible.append((float(pair["cityHeight"]),float(p95),lidar))
            ratios=[city_h/lidar_h for city_h,lidar_h,_ in eligible]
            key=f"iou_{iou_threshold:.2f}_ground_points_{point_threshold}"
            diagnostics[key]={
                "minimumIntersectionOverUnion":iou_threshold,
                "minimumGroundReferencedAndPositivePoints":point_threshold,
                "matchedOneToOnePairCount":len(matched),
                "pairsWithCityHeightAndLiDARSupport":len(eligible),
                "cityRawHeightSummary":numeric_summary([x[0] for x in eligible]),
                "lidarP95HeightAboveGroundMetresSummary":numeric_summary([x[1] for x in eligible]),
                "cityRawUnitsPerLiDARMetreRatio":numeric_summary(ratios),
                "medianGroundReferenceCoveragePercent":statistics.median([float(x[2].get("groundReferenceCoveragePercent") or 0) for x in eligible]) if eligible else None,
            }
    return {
        "matching":{
            "minimumIntersectionOverUnion":minimum_match_iou,
            "cityExistingPolygonCount":len(city_items),
            "cityExistingWithPositiveHeightCount":sum(h is not None for _,h in city_items),
            "overtureParentPolygonCount":len(overture_items),
            "oneToOneMatches":len(pairs),
            "ambiguousCityPolygons":ambiguous,
            "unmatchedCityPolygons":unmatched,
            "oneToOneCityHeightsPresent":sum(p["cityHeight"] is not None for p in pairs),
            "oneToOneMatchesWithParentLiDARAudit":sum(p["lidar"] is not None for p in pairs),
        },
        "heightDiagnostics":diagnostics,
        "interpretation":{
            "cityHeightUnitsVerified":False,
            "cityHeightReferenceVerified":False,
            "lidarCandidateIsRoofTruth":False,
            "independentAccuracyValidation":False,
            "productionEligible":False,
            "note":"Aggregate-only diagnostic. LAS class-1 first returns are unclassified and may include vegetation or other objects; ground is interpolated from the same 2017 LiDAR acquisition. CityWorks units, height reference, vertical datum, accuracy, and lineage remain unresolved. No City IDs, addresses, records, or geometries are emitted.",
        },
    }

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overture-geojson",type=Path,required=True)
    parser.add_argument("--lidar-candidates",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--max-features",type=int,default=5000)
    args=parser.parse_args()
    city=fetch_city_features(args.max_features)
    overture=json.loads(args.overture_geojson.read_text(encoding="utf-8"))
    lidar=json.loads(args.lidar_candidates.read_text(encoding="utf-8"))
    result={"reportSchemaVersion":"1.0.0","citySource":{"service":"CITYWORKS/CW_PRINT","layerId":3,"aoiWgs84":AOI,"queryLimit":args.max_features,"returnedFeatureCount":len(city)},
      "lidarSource":{"project":"MO_Saint_Louis_Lidar_2017_B17","horizontalCRS":lidar.get("horizontalCRS"),"verticalCRS":lidar.get("verticalCRS"),"candidateMethod":lidar.get("method")},
      **compare_cityworks_to_lidar(city,overture.get("features",[]),load_parent_lidar_audit(lidar))}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return 0

if __name__=="__main__": raise SystemExit(main())
