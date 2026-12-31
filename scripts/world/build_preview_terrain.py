#!/usr/bin/env python3
"""Acquire a bounded USGS 2017 bare-earth DEM grid for the downtown 3D preview."""
from __future__ import annotations
import argparse, gzip, hashlib, json, math
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import numpy as np

SERVICE_URL = "https://lidar.msdis.missouri.edu/arcgis/rest/services/MO_StLouis_2017_B17_DEM_UTM/ImageServer"
AOI_PATH = Path("research/aois/arch-downtown-preflight.geojson")
ANCHOR = {"longitude": -90.184914, "latitude": 38.624523,
          "name": "Gateway Arch site-level locator (game datum)", "source": "Library of Congress HAER MO-40",
          "source_url": "https://www.loc.gov/item/mo1124/"}
TARGET_EPSG = 6344
VERTICAL_EPSG = 5703
DEFAULT_WIDTH = 512
DEFAULT_HEIGHT = 544
USER_AGENT = "STL-World-Preview/1.0"

class TerrainPreviewError(ValueError):
    pass

def finite(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise TerrainPreviewError(label + " must be finite")
    return float(value)

def projected_aoi_bounds(aoi_path=AOI_PATH):
    from pyproj import CRS, Transformer
    document=json.loads(Path(aoi_path).read_text(encoding="utf-8"))
    if document.get("type")!="FeatureCollection" or len(document.get("features",[]))!=1:
        raise TerrainPreviewError("AOI must be a single-feature FeatureCollection")
    geometry=document["features"][0].get("geometry") or {}
    if geometry.get("type")!="Polygon":
        raise TerrainPreviewError("AOI must be a Polygon")
    rings=geometry.get("coordinates") or []
    if len(rings)!=1 or len(rings[0])<4 or rings[0][0]!=rings[0][-1]:
        raise TerrainPreviewError("AOI must have one closed exterior ring")
    transformer=Transformer.from_crs(CRS.from_user_input("OGC:CRS84"),CRS.from_epsg(TARGET_EPSG),
        always_xy=True,allow_ballpark=False,only_best=True)
    samples=[]
    ring=rings[0]
    for first,second in zip(ring,ring[1:]):
        for step in range(33):
            f=step/32
            x=first[0]+(second[0]-first[0])*f
            y=first[1]+(second[1]-first[1])*f
            samples.append(transformer.transform(x,y,errcheck=True))
    values=[(finite(x,"projected easting"),finite(y,"projected northing")) for x,y in samples]
    return {"xmin":min(p[0] for p in values),"ymin":min(p[1] for p in values),
            "xmax":max(p[0] for p in values),"ymax":max(p[1] for p in values)}, transformer

def export_dem(bounds,width=DEFAULT_WIDTH,height=DEFAULT_HEIGHT,timeout=180):
    params={"bbox":",".join(f"{bounds[k]:.3f}" for k in ("xmin","ymin","xmax","ymax")),
        "bboxSR":str(TARGET_EPSG),"imageSR":str(TARGET_EPSG),"size":f"{width},{height}",
        "format":"tiff","pixelType":"F32","interpolation":"RSP_BilinearInterpolation","adjustAspectRatio":"false","noData":"0","noDataInterpretation":"esriNoDataMatchAny","f":"image"}
    url=SERVICE_URL+"/exportImage?"+urlencode(params)
    request=Request(url,headers={"User-Agent":USER_AGENT,"Accept":"image/tiff,application/octet-stream"})
    with urlopen(request,timeout=timeout) as response:
        data=response.read()
        content_type=response.headers.get("Content-Type","").lower()
    if not data or b"<html" in data[:256].lower() or b'"error"' in data[:512].lower():
        raise TerrainPreviewError("USGS DEM ImageServer did not return a TIFF image")
    if "tiff" not in content_type and not data.startswith((b"II*\x00",b"MM\x00*")):
        raise TerrainPreviewError("DEM response is not a TIFF image (content type: "+content_type+")")
    return data,{"requestUrl":url,"contentType":content_type,"responseBytes":len(data)}

def bilinear_sample(array,transform,x,y):
    col_f=(x-transform.c)/transform.a-0.5
    row_f=(y-transform.f)/transform.e-0.5
    col0=math.floor(col_f); row0=math.floor(row_f)
    col1=col0+1; row1=row0+1
    if row0<0 or col0<0 or row1>=array.shape[0] or col1>=array.shape[1]:
        raise TerrainPreviewError("vertical anchor falls outside the DEM grid")
    fx=col_f-col0; fy=row_f-row0
    v00=float(array[row0,col0]); v10=float(array[row0,col1])
    v01=float(array[row1,col0]); v11=float(array[row1,col1])
    weighted=((v00,(1-fx)*(1-fy)),(v10,fx*(1-fy)),(v01,(1-fx)*fy),(v11,fx*fy))
    if any(weight>1e-12 and not math.isfinite(value) for value,weight in weighted):
        raise TerrainPreviewError("vertical anchor bilinear sample intersects NoData")
    return sum(value*weight for value,weight in weighted if weight>1e-12)

def build_products(tiff_bytes,bounds,anchor_e,anchor_n,width,height):
    try:
        from rasterio.io import MemoryFile
    except ImportError as exc:
        raise TerrainPreviewError("install rasterio for GeoTIFF decoding") from exc
    with MemoryFile(tiff_bytes) as memory:
        with memory.open() as dataset:
            if dataset.count!=1 or dataset.width!=width or dataset.height!=height:
                raise TerrainPreviewError("DEM TIFF dimensions or band count do not match the request")
            if dataset.crs is None:
                raise TerrainPreviewError("DEM TIFF is missing its coordinate reference system")
            from pyproj import CRS
            actual_epsg=CRS.from_wkt(dataset.crs.to_wkt()).to_epsg()
            if actual_epsg!=TARGET_EPSG:
                raise TerrainPreviewError("DEM TIFF CRS must resolve to EPSG:6344; received "+str(dataset.crs))
            transform=dataset.transform
            if transform.a<=0 or transform.e>=0 or abs(transform.b)>1e-9 or abs(transform.d)>1e-9:
                raise TerrainPreviewError("DEM TIFF must be north-up with positive eastward pixel spacing")
            pixel=max(abs(transform.a),abs(transform.e))
            for actual,expected in ((dataset.bounds.left,bounds["xmin"]),(dataset.bounds.bottom,bounds["ymin"]),
                                    (dataset.bounds.right,bounds["xmax"]),(dataset.bounds.top,bounds["ymax"])):
                if abs(actual-expected)>pixel*2.1:
                    raise TerrainPreviewError("DEM TIFF extent differs materially from the requested AOI")
            array=dataset.read(1).astype(np.float64)
            nodata=dataset.nodata
            mask=dataset.read_masks(1)==0
            if nodata is not None:
                mask |= array==nodata
            # The ImageServer can encode uncovered water/edge cells as zero. The
            # export request explicitly tags zero as NoData; fail closed if the
            # service omits that mask rather than treating zero as ground.
            unmasked_zero=(array==0) & ~mask
            diagnostics={"crs":str(dataset.crs),"nodata":nodata,"maskFlags":[str(flag) for flag in dataset.mask_flag_enums[0]],
                "maskedPixelCount":int(np.count_nonzero(mask)),"unmaskedZeroPixelCount":int(np.count_nonzero(unmasked_zero)),
                "validMinimumValue":float(np.min(array[~mask])) if np.any(~mask) else None,
                "validMaximumValue":float(np.max(array[~mask])) if np.any(~mask) else None}
            print("DEM raster diagnostics: "+json.dumps(diagnostics,sort_keys=True))
            if np.any(unmasked_zero):
                raise TerrainPreviewError("ImageServer returned zero pixels without a NoData mask; count="+str(diagnostics["unmaskedZeroPixelCount"]))
            valid=~mask
            if not valid.any() or not np.isfinite(array[valid]).all():
                raise TerrainPreviewError("DEM grid has no valid pixels or contains non-finite valid elevations")
            array[mask]=np.nan
            anchor_z=bilinear_sample(array,transform,anchor_e,anchor_n)
            relative=(array-anchor_z).astype("<f4")
            if not np.isfinite(relative[valid]).all():
                raise TerrainPreviewError("valid relative terrain elevations are non-finite")
            relative[mask]=np.nan
            header={
                "type":"STLPreviewTerrainGrid","schema_version":"0.2.0",
                "width":int(width),"height":int(height),
                "origin_east":float(transform.c+transform.a*0.5-anchor_e),
                "origin_north":float(transform.f+transform.e*0.5-anchor_n),
                "origin_east_absolute":float(transform.c+transform.a*0.5),
                "origin_north_absolute":float(transform.f+transform.e*0.5),
                "origin_reference":"centre_of_sample_at_row_0_column_0",
                "grid_registration":"pixel_center",
                "row_order":"north_to_south",
                "column_order":"west_to_east",
                "array_order":"C_row_major",
                "column_step_east_m":float(transform.a),
                "row_step_north_m":float(transform.e),
                "spacing_east":float(transform.a),"spacing_north":float(-transform.e),
                "vertical_base":"relative_to_game_coordinate_datum_elevation",
                "anchor_elevation_metres":float(anchor_z),
                "no_data_count":int(np.count_nonzero(mask)),
                "valid_pixel_count":int(np.count_nonzero(valid)),
                "no_data_policy":"zero-valued ImageServer cells are accepted only when explicitly tagged by the returned GeoTIFF NoData mask; masked cells remain NaN and are omitted from terrain triangles.",
                "elevation_min_relative_metres":float(relative[valid].min()),
                "elevation_max_relative_metres":float(relative[valid].max()),
                "coordinate_reference":{"horizontal":"EPSG:6344","vertical":"EPSG:5703",
                    "horizontal_axis_order":["east","north"],"vertical_units":"metres"},
                "source":{"provider":"U.S. Geological Survey 3D Elevation Program",
                    "hosting_service":"Missouri Spatial Data Information Service (MSDIS)",
                    "service_url":SERVICE_URL,"project":"MO_Saint_Louis_Lidar_2017_B17",
                    "acquisition_year":2017,"product":"1 m bare-earth DEM","source_pixel_size_metres":1,
                    "horizontal_crs":"EPSG:6344","vertical_crs":"EPSG:5703 / NAVD88 GEOID12B",
                    "project_qc":{"NVA_RMSEz_metres":0.037,"VVA_RMSEz_metres":0.044,
                        "scope":"project-wide checkpoint statistics; not a local terrain accuracy guarantee"},
                    "attribution":"U.S. Geological Survey 3D Elevation Program; hosted by MSDIS"},
                "preview_frame":{"status":"adopted_game_coordinate_datum",
                    "anchor":ANCHOR,"anchor_easting":float(anchor_e),"anchor_northing":float(anchor_n),
                    "anchor_precision_class":"site_level_locator","anchor_source":ANCHOR["source"],
                    "survey_control":False,"anchor_elevation_is_vertical_normalization_only":True},
                "limitations":["AOI is a provisional rectangular preflight extent, not the final Ring 0 boundary.",
                    "The terrain represents the 2017 bare-earth DEM epoch, not current surface conditions.",
                    "DEM values are bilinearly resampled to the preview grid; the runtime mesh is not a survey surface.",
                    "Vertical coordinates are normalized to the adopted HAER site-level game datum, not the surveyed Arch midpoint.",
                    "Project-wide accuracy statistics are not local per-pixel guarantees."]
            }
            raw=relative.tobytes(order="C")
    compressed=gzip.compress(raw,compresslevel=9,mtime=0)
    header["data_encoding"]="gzip-compressed little-endian float32 C-order row-major; row 0 is northmost and columns increase eastward"
    header["data_bytes"]=len(raw)
    header["data_gzip_bytes"]=len(compressed)
    header["data_sha256"]=hashlib.sha256(raw).hexdigest()
    header["data_gzip_sha256"]=hashlib.sha256(compressed).hexdigest()
    return header,compressed

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aoi",default=str(AOI_PATH))
    parser.add_argument("--width",type=int,default=DEFAULT_WIDTH)
    parser.add_argument("--height",type=int,default=DEFAULT_HEIGHT)
    parser.add_argument("--header-output",default="public/data/terrain-preview.json")
    parser.add_argument("--data-output",default="public/data/terrain-preview.bin.gz")
    args=parser.parse_args()
    if not 16<=args.width<=2048 or not 16<=args.height<=2048:
        raise TerrainPreviewError("terrain preview dimensions must be between 16 and 2048")
    bounds,transformer=projected_aoi_bounds(Path(args.aoi))
    anchor_e,anchor_n=transformer.transform(ANCHOR["longitude"],ANCHOR["latitude"],errcheck=True)
    tiff,request_info=export_dem(bounds,args.width,args.height)
    header,compressed=build_products(tiff,bounds,anchor_e,anchor_n,args.width,args.height)
    raw_accuracy = transformer.accuracy
    accuracy = float(raw_accuracy) if isinstance(raw_accuracy, (int, float)) and not isinstance(raw_accuracy, bool) else None
    header["preview_frame"]["anchor_transform_accuracy_m"] = accuracy if accuracy is not None and math.isfinite(accuracy) and accuracy >= 0 else None
    header["acquisition_request"]=request_info
    header_path=Path(args.header_output); data_path=Path(args.data_output)
    header["data_file"] = data_path.name
    header_path.parent.mkdir(parents=True,exist_ok=True); data_path.parent.mkdir(parents=True,exist_ok=True)
    header_path.write_text(json.dumps(header,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    data_path.write_bytes(compressed)
    print(json.dumps({k:header[k] for k in ("width","height","spacing_east","spacing_north",
        "anchor_elevation_metres","elevation_min_relative_metres","elevation_max_relative_metres",
        "data_bytes","data_gzip_bytes","data_sha256","data_gzip_sha256")},indent=2))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
