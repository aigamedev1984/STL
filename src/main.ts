import "./style.css";
import {
  AmbientLight,
  type Camera,
  Color,
  DirectionalLight,
  Fog,
  Group,
  LineSegments,
  Mesh,
  MeshStandardMaterial,
  PerspectiveCamera,
  Scene,
  SphereGeometry,
  MeshBasicMaterial,
  WebGLRenderer,
  Vector3,
} from "three";
import { createGatewayArchGeometry, gatewayArchDesignMetrics } from "./world/gatewayArchGeometry";
import { geocodeStLouisAddress, projectWgs84ToLocalFrame } from "./world/addressNavigation";
import type { TerrainHeightSampler } from "./world/terrainPreview";
import { worldLightingAt } from "./world/WorldClock";
import { createBuildingPreview } from "./world/buildingPreview";
import { createRoadPreview } from "./world/roadPreview";
import { createTerrainPreview } from "./world/terrainPreview";
import { createCompositeTerrainSampler, getTerrainOverlayBaseY } from "./world/terrainComposition";
import { loadLocalMapAssets } from "./world/mapAssets";
import { loadCitywideTerrain } from "./world/citywideAssets";
import { CitywideBuildingTileStreamer, loadCitywideBuildingTileIndex } from "./world/citywideBuildingTiles";
import { loadCitywideBusinessSemanticIndex } from "./world/citywideBusinessSemantics";
import { CitywideRoadTileStreamer, loadCitywideRoadTileIndex } from "./world/citywideRoadTiles";
import { CitywideRoadSurfaceTileStreamer, loadCitywideRoadSurfaceTileIndex } from "./world/citywideRoadSurfaceTiles";
import { CitywideResidentialEstimateTileStreamer, loadCitywideResidentialEstimateTileIndex } from "./world/citywideResidentialEstimateTiles";
import { CitywideGreenSpaceTileStreamer, loadCitywideGreenSpaceTileIndex } from "./world/citywideGreenSpaceTiles";
import { CitywideWaterTileStreamer, loadCitywideWaterTileIndex } from "./world/citywideWaterTiles";
import { CitywideBridgeStreamer, loadCitywideBridgeInventory } from "./world/citywideBridges";

const root = document.querySelector<HTMLElement>("#scene-root");
const positionReadout = document.querySelector<HTMLElement>("#position-readout");
const fpsReadout = document.querySelector<HTMLElement>("#fps-readout");
const dataStatus = document.querySelector<HTMLElement>("#data-status");
const timeInput = document.querySelector<HTMLInputElement>("#time-of-day");
const timeLabel = document.querySelector<HTMLOutputElement>("#time-label");
const addressForm = document.querySelector<HTMLFormElement>("#address-form");
const addressInput = document.querySelector<HTMLInputElement>("#address-input");
const addressStatus = document.querySelector<HTMLElement>("#address-status");
const addressSubmit = document.querySelector<HTMLButtonElement>("#address-submit");
if (!root || !positionReadout || !fpsReadout || !dataStatus || !timeInput || !timeLabel
    || !addressForm || !addressInput || !addressStatus || !addressSubmit) {
  throw new Error("Required explorer UI elements are missing.");
}

const scene = new Scene();
scene.background = new Color(0x101a2d);
scene.fog = new Fog(0x101a2d, 900, 5200);

const camera = new PerspectiveCamera(65, 1, 0.1, 8000);
camera.position.set(0, 250, 1450);
let yaw = 0;
let pitch = -0.13;

const renderer = new WebGLRenderer({
  antialias: true,
  alpha: false,
  powerPreference: "high-performance",
});
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.outputColorSpace = "srgb";
renderer.toneMappingExposure = 1;
renderer.setSize(root.clientWidth, root.clientHeight);
renderer.domElement.setAttribute("aria-label", "3D Saint Louis scene");
root.appendChild(renderer.domElement);

const ambient = new AmbientLight(0xc6d7e5, 0.7);
scene.add(ambient);
const sun = new DirectionalLight(0xffe2b6, 2);
sun.position.set(-220, 360, 180);
scene.add(sun);

const world = new Group();
scene.add(world);

const addressMarker = new Mesh(
  new SphereGeometry(2.2, 12, 8),
  new MeshBasicMaterial({ color: 0xffcf70, depthTest: false }),
);
addressMarker.name = "address-navigation-marker";
addressMarker.visible = false;
addressMarker.renderOrder = 10;
world.add(addressMarker);

const archMaterial = new MeshStandardMaterial({
  color: 0xc4c9c8,
  metalness: 0.62,
  roughness: 0.34,
});
const arch = new Mesh(createGatewayArchGeometry(), archMaterial);
arch.name = "gateway-arch-design-reference";
arch.rotation.y = Math.PI / 2;
world.add(arch);

const previewStatus = { terrain:"loading", buildings:"loading", roads:"loading", residential:"loading", greenSpace:"loading", water:"loading", citywide:"loading" };
const refreshPreviewStatus = ():void => { dataStatus.textContent="Terrain: "+previewStatus.terrain+" · Buildings: "+previewStatus.buildings+" · Roads: "+previewStatus.roads+" · Residential estimates: "+previewStatus.residential+" · Green spaces: "+previewStatus.greenSpace+" · Water: "+previewStatus.water+" · Citywide: "+previewStatus.citywide; };
let citywideTerrainUpdate: ((camera: Camera, now: number) => void) | null = null;
let citywideStreamer: CitywideBuildingTileStreamer | null = null;
let citywideRoadStreamer: CitywideRoadTileStreamer | null = null;
let citywideRoadSurfaceStreamer: CitywideRoadSurfaceTileStreamer | null = null;
let citywideResidentialEstimateStreamer: CitywideResidentialEstimateTileStreamer | null = null;
let citywideGreenSpaceStreamer: CitywideGreenSpaceTileStreamer | null = null;
let citywideWaterStreamer: CitywideWaterTileStreamer | null = null;
let citywideBridgeStreamer: CitywideBridgeStreamer | null = null;
let legacyBuildingGroup: Group | null = null;
let legacyRoadGroup: Group | null = null;
let citywideBuildingsActivated = false;
let citywideRoadsActivated = false;
let addressNavigationFrame: {
  anchorEasting: number;
  anchorNorthing: number;
  terrainSampler: TerrainHeightSampler;
  baseY: number;
} | null = null;
const geocoderEndpointOverride = new URLSearchParams(window.location.search).get("geocoder") ?? undefined;
const disposeBuildingGroup = (group: Group):void => {
 group.traverse(object => {
  if (object instanceof Mesh || object instanceof LineSegments) {
   object.geometry.dispose();
   const materials=Array.isArray(object.material)?object.material:[object.material];
   materials.forEach(material=>material.dispose());
  }
 });
};
const loadLocalWorld = async ():Promise<void> => {
 const assets=await loadLocalMapAssets();
 const [citywideTerrain,indexResult,businessSemanticIndexResult,roadIndexResult,roadSurfaceIndexResult,residentialEstimateIndexResult,greenSpaceIndexResult,waterIndexResult,bridgeInventoryResult]=await Promise.all([
  loadCitywideTerrain().catch((error:unknown)=>{console.warn("Citywide terrain unavailable; retaining downtown terrain.",error);return null;}),
  loadCitywideBuildingTileIndex().catch((error:unknown)=>{console.warn("Citywide building tiles unavailable; retaining downtown buildings.",error);return null;}),
  loadCitywideBusinessSemanticIndex().catch((error:unknown)=>{console.info("Citywide building business/zoning semantics unavailable; buildings will retain their existing rendering.",error);return null;}),
  loadCitywideRoadTileIndex().catch((error:unknown)=>{console.warn("Citywide OSM road tiles unavailable; retaining downtown roads.",error);return null;}),
  loadCitywideRoadSurfaceTileIndex().catch((error:unknown)=>{console.info("Terrain-conformed road surface tiles are unavailable or fail coverage/frame validation; using the existing OSM road layer.",error);return null;}),
  loadCitywideResidentialEstimateTileIndex().catch((error:unknown)=>{console.warn("Citywide residential estimate tiles unavailable; using observed source buildings only.",error);return null;}),
  loadCitywideGreenSpaceTileIndex().catch((error:unknown)=>{console.warn("Citywide green-space tiles unavailable; retaining terrain and building layers.",error);return null;}),
  loadCitywideWaterTileIndex().catch((error:unknown)=>{console.warn("Citywide water tiles unavailable; retaining other map layers.",error);return null;}),
  loadCitywideBridgeInventory().catch((error:unknown)=>{console.warn("Citywide bridge inventory unavailable; roads will remain at terrain level.",error);return null;}),
 ]);
 let citywideIndex=indexResult;
 let businessSemanticIndex=businessSemanticIndexResult;
 let citywideRoadIndex=roadIndexResult;
 let citywideRoadSurfaceIndex=roadSurfaceIndexResult;
 let residentialEstimateIndex=residentialEstimateIndexResult;
 let greenSpaceIndex=greenSpaceIndexResult;
 let waterIndex=waterIndexResult;
 let bridgeInventory=bridgeInventoryResult;
 if(citywideTerrain&&citywideIndex){
  const [tileAnchorEast,tileAnchorNorth]=citywideIndex.preview_frame.anchor_projected_m;
  const terrainAnchorEast=citywideTerrain.header.preview_frame.anchor_easting;
  const terrainAnchorNorth=citywideTerrain.header.preview_frame.anchor_northing;
  if(!Number.isFinite(tileAnchorEast)||!Number.isFinite(tileAnchorNorth)
      ||Math.abs(tileAnchorEast-terrainAnchorEast)>0.01
      ||Math.abs(tileAnchorNorth-terrainAnchorNorth)>0.01){
    console.error("Citywide terrain and building tiles use different projected preview anchors; disabling citywide buildings.");
    citywideIndex=null;
  }
 }else if(citywideIndex){
  console.warn("Citywide building tiles require the matching citywide terrain; retaining downtown buildings.");
  citywideIndex=null;
 }
 if(businessSemanticIndex&&citywideIndex&&citywideTerrain){
  const [businessAnchorEast,businessAnchorNorth]=businessSemanticIndex.coordinate_reference.preview_anchor_projected_m;
  const [buildingAnchorEast,buildingAnchorNorth]=citywideIndex.preview_frame.anchor_projected_m;
  const buildingTileIds=new Set(citywideIndex.tiles.map(tile=>tile.tile_id));
  if(!Number.isFinite(businessAnchorEast)||!Number.isFinite(businessAnchorNorth)
      ||Math.abs(businessAnchorEast-buildingAnchorEast)>0.01
      ||Math.abs(businessAnchorNorth-buildingAnchorNorth)>0.01
      ||businessSemanticIndex.source.building_tile_index_sha256!==citywideIndex.index_sha256
      ||businessSemanticIndex.assets.tiles.some(tile=>!buildingTileIds.has(tile.tile_id))){
    console.error("Citywide business semantics and building tiles use different source frames or tile identities; disabling business semantics.");
    businessSemanticIndex=null;
  }
 }else if(businessSemanticIndex){
  console.info("Citywide business semantics require the matching citywide building and terrain packages; disabling semantic streaming.");
  businessSemanticIndex=null;
 }
 if(greenSpaceIndex&&citywideTerrain){
  const [greenAnchorEast,greenAnchorNorth]=greenSpaceIndex.preview_frame.anchor_projected_m;
  const terrainAnchorEast=citywideTerrain.header.preview_frame.anchor_easting;
  const terrainAnchorNorth=citywideTerrain.header.preview_frame.anchor_northing;
  if(greenSpaceIndex.tile_size_m!==500
      ||!Number.isFinite(greenAnchorEast)||!Number.isFinite(greenAnchorNorth)
      ||Math.abs(greenAnchorEast-terrainAnchorEast)>0.01
      ||Math.abs(greenAnchorNorth-terrainAnchorNorth)>0.01){
    console.error("Citywide green spaces and terrain use different projected frames; disabling green spaces.");
    greenSpaceIndex=null;
  }
 }else if(greenSpaceIndex){
  console.warn("Citywide green-space tiles require matching citywide terrain; disabling green spaces.");
  greenSpaceIndex=null;
 }
 if(residentialEstimateIndex&&citywideTerrain){
  const [estimateAnchorEast,estimateAnchorNorth]=residentialEstimateIndex.preview_frame.anchor_projected_m;
  const terrainAnchorEast=citywideTerrain.header.preview_frame.anchor_easting;
  const terrainAnchorNorth=citywideTerrain.header.preview_frame.anchor_northing;
  if(!Number.isFinite(estimateAnchorEast)||!Number.isFinite(estimateAnchorNorth)
      ||Math.abs(estimateAnchorEast-terrainAnchorEast)>0.01
      ||Math.abs(estimateAnchorNorth-terrainAnchorNorth)>0.01){
    console.error("Citywide residential estimates and terrain use different projected preview anchors; disabling estimated buildings.");
    residentialEstimateIndex=null;
  }
 }else if(residentialEstimateIndex){
  console.warn("Citywide residential estimates require the matching citywide terrain; disabling estimates.");
  residentialEstimateIndex=null;
 }
 if(bridgeInventory&&citywideTerrain){
  const [bridgeAnchorEast,bridgeAnchorNorth]=bridgeInventory.manifest.preview_frame.anchor_projected_m;
  const terrainAnchorEast=citywideTerrain.header.preview_frame.anchor_easting;
  const terrainAnchorNorth=citywideTerrain.header.preview_frame.anchor_northing;
  if(!Number.isFinite(bridgeAnchorEast)||!Number.isFinite(bridgeAnchorNorth)
      ||Math.abs(bridgeAnchorEast-terrainAnchorEast)>0.01
      ||Math.abs(bridgeAnchorNorth-terrainAnchorNorth)>0.01){
    console.error("Citywide bridge inventory and terrain use different projected frames; disabling bridges.");
    bridgeInventory=null;
  }
 }else if(bridgeInventory){
  console.warn("Citywide bridges require the matching citywide terrain; disabling bridge structures.");
  bridgeInventory=null;
 }
 if(citywideRoadSurfaceIndex&&citywideTerrain){
  const [surfaceAnchorEast,surfaceAnchorNorth]=citywideRoadSurfaceIndex.preview_frame.anchor_projected_m;
  const terrainAnchorEast=citywideTerrain.header.preview_frame.anchor_easting;
  const terrainAnchorNorth=citywideTerrain.header.preview_frame.anchor_northing;
  if(citywideRoadSurfaceIndex.tile_size_m!==500
      ||Math.abs(surfaceAnchorEast-terrainAnchorEast)>0.01
      ||Math.abs(surfaceAnchorNorth-terrainAnchorNorth)>0.01){
    console.error("Terrain-conformed road surfaces and terrain use different projected frames; disabling road surfaces.");
    citywideRoadSurfaceIndex=null;
  }
 }else if(citywideRoadSurfaceIndex){
  console.warn("Terrain-conformed road surfaces require matching citywide terrain; disabling road surfaces.");
  citywideRoadSurfaceIndex=null;
 }
 if(citywideRoadIndex&&!citywideRoadSurfaceIndex){
  if(citywideTerrain&&citywideIndex){
    const [roadAnchorEast,roadAnchorNorth]=citywideRoadIndex.preview_frame.anchor_projected_m;
    const [buildingAnchorEast,buildingAnchorNorth]=citywideIndex.preview_frame.anchor_projected_m;
    if(citywideRoadIndex.tile_size_m!==citywideIndex.tile_size_m
        ||Math.abs(roadAnchorEast-buildingAnchorEast)>0.01
        ||Math.abs(roadAnchorNorth-buildingAnchorNorth)>0.01){
      console.error("Citywide OSM roads and building tiles use different projected frames; disabling citywide roads.");
      citywideRoadIndex=null;
    }
  }else{
    console.warn("Citywide OSM roads require the matching citywide terrain/building frame; retaining downtown roads.");
    citywideRoadIndex=null;
  }
 }
 const citywideBaseY=-8.5;
 if(citywideTerrain){world.add(citywideTerrain.group);citywideTerrainUpdate=citywideTerrain.update;}
 const downtownAnchorElevation=assets.terrainHeader.anchor_elevation_metres;
 const citywideAnchorElevation=citywideTerrain?.header.anchor_elevation_metres??null;
 const downtownTerrainBaseY=citywideTerrain
  ?getTerrainOverlayBaseY(citywideBaseY,downtownAnchorElevation,citywideAnchorElevation as number,0.05)
  :citywideBaseY;
 const terrain=createTerrainPreview(assets.terrainHeader,assets.terrainElevations,downtownTerrainBaseY);
 world.add(terrain.group);
 const terrainSampler=createCompositeTerrainSampler(
  terrain.sampleHeight,citywideTerrain?.sampleHeight??null,
  downtownAnchorElevation,citywideAnchorElevation,
 );
 if (citywideTerrain) {
  addressNavigationFrame = {
   anchorEasting: citywideTerrain.header.preview_frame.anchor_easting,
   anchorNorthing: citywideTerrain.header.preview_frame.anchor_northing,
   terrainSampler,
   baseY: citywideBaseY,
  };
 }
 const archHalfSpan = gatewayArchDesignMetrics().halfSpanMetres;
 try {
  const northFootHeight = terrainSampler(0, archHalfSpan);
  const southFootHeight = terrainSampler(0, -archHalfSpan);
  if (northFootHeight !== null && southFootHeight !== null && arch.geometry.boundingBox) {
   const averageFootGroundY = citywideBaseY + (northFootHeight + southFootHeight) / 2;
   arch.position.y = averageFootGroundY - arch.geometry.boundingBox.min.y;
   console.info("Gateway Arch aligned to the local terrain surface.", {
    northFootHeight, southFootHeight, verticalPlacement: arch.position.y,
    orientation: "north-south",
   });
  } else {
   console.warn("Gateway Arch ground alignment is unavailable; terrain samples at its feet were missing.");
  }
 } catch (error) {
  console.warn("Gateway Arch ground alignment could not sample the terrain.", error);
 }
 previewStatus.terrain=(citywideTerrain?"Citywide + downtown detail / ":"Downtown fallback / ")+terrain.width+"×"+terrain.height+" detail grid / "+terrain.minElevation.toFixed(1)+" to "+terrain.maxElevation.toFixed(1)+" m / "+terrain.noDataCount+" NoData";
 refreshPreviewStatus();
 const buildings=createBuildingPreview(assets.buildings,-8.5,terrainSampler);
 world.add(buildings.group);
 legacyBuildingGroup=buildings.group;
 previewStatus.buildings=buildings.footprintCount+" fallback footprints / "+buildings.extrudedBuildingCount+" tagged heights";
 refreshPreviewStatus();
 const roads=createRoadPreview(assets.roads,-8.5,terrainSampler);
 world.add(roads.group);
 legacyRoadGroup=roads.group;
 previewStatus.roads=roads.roadCount+" downtown fallback centerlines / "+roads.skippedEdgeCount+" edges over NoData";
 previewStatus.residential="waiting for estimate tiles";
 if(citywideIndex&&citywideTerrain){
  citywideStreamer=new CitywideBuildingTileStreamer(world,citywideIndex,terrainSampler,-8.5,citywideTerrain.minElevation,citywideTerrain.maxElevation,businessSemanticIndex);
  const zoningSummary=businessSemanticIndex?" / "+businessSemanticIndex.summary.buildings_with_commercial_zoning+" building records linked to commercial zoning + "+businessSemanticIndex.summary.buildings_with_industrial_zoning+" linked to industrial zoning":"";
  previewStatus.citywide=citywideIndex.tiles.length+" building tiles indexed; "+(businessSemanticIndex?businessSemanticIndex.summary.city_building_count+" building records in the use index"+zoningSummary:"business/zoning semantics unavailable")+"; streaming near camera";
 }else previewStatus.citywide="citywide building package unavailable";
 if(residentialEstimateIndex&&citywideTerrain){
  citywideResidentialEstimateStreamer=new CitywideResidentialEstimateTileStreamer(world,residentialEstimateIndex,terrainSampler,-8.5,citywideTerrain.minElevation,citywideTerrain.maxElevation);
  previewStatus.residential=residentialEstimateIndex.summary.feature_count+" approximate residential buildings indexed; streaming near camera · FEMA/NGA/ORNL (ODbL-1.0)";
 }else previewStatus.residential="no approximate residential package";
 if(greenSpaceIndex&&citywideTerrain){
  citywideGreenSpaceStreamer=new CitywideGreenSpaceTileStreamer(world,greenSpaceIndex,terrainSampler,-8.5,citywideTerrain.minElevation,citywideTerrain.maxElevation);
  previewStatus.greenSpace=greenSpaceIndex.summary.source_feature_count+" park/green-space features indexed; streaming near camera · OSM (ODbL-1.0)";
 }else previewStatus.greenSpace="no citywide green-space package";
 if(waterIndex&&citywideTerrain){
  citywideWaterStreamer=new CitywideWaterTileStreamer(world,waterIndex,terrainSampler,-8.5,citywideTerrain.minElevation,citywideTerrain.maxElevation);
  previewStatus.water=waterIndex.summary.source_feature_count+" mapped water features indexed; streaming near camera";
 }else previewStatus.water="no citywide water package";
 if(citywideRoadSurfaceIndex&&citywideTerrain){
  citywideRoadSurfaceStreamer=new CitywideRoadSurfaceTileStreamer(world,citywideRoadSurfaceIndex,-8.5,citywideTerrain.minElevation,citywideTerrain.maxElevation);
  previewStatus.roads=citywideRoadSurfaceIndex.summary.triangle_count.toLocaleString()+" terrain-conformed road triangles indexed; streaming near camera";
 }else if(citywideRoadIndex&&citywideTerrain){
  citywideRoadStreamer=new CitywideRoadTileStreamer(world,citywideRoadIndex,terrainSampler,-8.5,citywideTerrain.minElevation,citywideTerrain.maxElevation);
  previewStatus.roads+=" / "+citywideRoadIndex.summary.source_way_count+" OSM ways indexed";
 }
 if(bridgeInventory&&citywideTerrain){
  citywideBridgeStreamer=new CitywideBridgeStreamer(
   world,
   bridgeInventory.records,
   terrainSampler,
   -8.5,
   (east,north)=>citywideWaterStreamer?.sampleWaterSurfaceHeightAt(east,north)??null,
   ()=>citywideWaterStreamer?.getSurfaceRevision()??0,
  );
  previewStatus.roads+=" / "+bridgeInventory.records.length+" bridge spans indexed";
 }
 refreshPreviewStatus();
 console.info("Loaded local STL map snapshot.",assets.manifest.summary);
};
void loadLocalWorld().catch((error:unknown)=>{previewStatus.terrain="map assets unavailable";previewStatus.buildings="not loaded";previewStatus.roads="not loaded";previewStatus.citywide="not loaded";previewStatus.greenSpace="not loaded";refreshPreviewStatus();console.error("Unable to load locally generated STL map assets.",error);});

const keyState = new Set<string>();
let dragging = false;
let lastPointerX = 0;
let lastPointerY = 0;
let lastFrame = performance.now();
let elapsed = 0;
let frameCount = 0;
let fps = 0;

const resize = (): void => {
  const width = Math.max(1, root.clientWidth);
  const height = Math.max(1, root.clientHeight);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  renderer.setSize(width, height);
};
const resizeObserver = new ResizeObserver(resize);
resizeObserver.observe(root);

const updateLighting = (minuteOfDay: number): void => {
  const state = worldLightingAt(minuteOfDay);
  const sky = new Color(state.skyColor);
  scene.background = sky;
  scene.fog = new Fog(sky, 900, 5200);
  ambient.intensity = state.ambientIntensity;
  sun.intensity = state.directionalIntensity;
  const angle = state.normalizedDay * Math.PI * 2 - Math.PI / 2;
  sun.position.set(Math.cos(angle) * 420, Math.max(25, Math.sin(angle) * 420), 180);
  sun.color.set(state.daylight > 0.2 ? 0xffe5c4 : 0x829bc7);
  archMaterial.color.set(state.daylight > 0.15 ? 0xc4c9c8 : 0x778ba4);
  renderer.render(scene, camera);
};

const updateTimeLabel = (): void => {
  const minute = Number(timeInput.value);
  const hours = Math.floor(minute / 60);
  const minutes = minute % 60;
  timeLabel.value = `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}`;
  timeLabel.textContent = timeLabel.value;
  updateLighting(minute);
};
timeInput.addEventListener("input", updateTimeLabel);
updateTimeLabel();

const onKeyDown = (event: KeyboardEvent): void => {
  const target = event.target;
  if (target instanceof HTMLElement
      && (target.isContentEditable || target.closest("input, textarea, select, button"))) return;
  const key = event.key.toLowerCase();
  if (["w", "a", "s", "d", "q", "e", "shift"].includes(key)) {
    event.preventDefault();
    keyState.add(key);
  }
};
const onKeyUp = (event: KeyboardEvent): void => { keyState.delete(event.key.toLowerCase()); };
window.addEventListener("keydown", onKeyDown);
window.addEventListener("keyup", onKeyUp);
window.addEventListener("blur", () => keyState.clear());

addressForm.addEventListener("submit", async (event: SubmitEvent) => {
  event.preventDefault();
  const query = addressInput.value.trim();
  if (!query) {
    addressStatus.textContent = "Enter a Saint Louis street address.";
    return;
  }
  if (!addressNavigationFrame) {
    addressStatus.textContent = "The citywide map is still loading. Try again when terrain is ready.";
    return;
  }

  addressSubmit.disabled = true;
  addressStatus.textContent = "Looking up address…";
  try {
    const result = await geocodeStLouisAddress(query, geocoderEndpointOverride ?? undefined);
    const frame = addressNavigationFrame;
    if (!frame) throw new Error("The citywide navigation frame is not ready.");
    const local = projectWgs84ToLocalFrame(
      result.longitude, result.latitude, frame.anchorEasting, frame.anchorNorthing,
    );
    let terrainHeight: number | null = null;
    try {
      terrainHeight = frame.terrainSampler(local.east, local.north);
    } catch {
      terrainHeight = null;
    }
    const groundY = frame.baseY + (terrainHeight ?? 0);
    const cameraHeight = 145;
    const cameraOffset = 210;
    keyState.clear();
    camera.position.set(local.east, groundY + cameraHeight, -local.north + cameraOffset);
    yaw = 0;
    pitch = -Math.atan2(cameraHeight, cameraOffset);
    addressMarker.position.set(local.east, groundY + 2.2, -local.north);
    addressMarker.visible = true;
    addressStatus.textContent = "Located: " + result.displayName
      + (terrainHeight === null ? " · terrain sample unavailable" : " · camera moved");
  } catch (error) {
    addressStatus.textContent = error instanceof Error ? error.message : "Address lookup failed.";
  } finally {
    addressSubmit.disabled = false;
  }
});

renderer.domElement.addEventListener("pointerdown", (event: PointerEvent) => {
  dragging = true;
  lastPointerX = event.clientX;
  lastPointerY = event.clientY;
  renderer.domElement.setPointerCapture(event.pointerId);
});
renderer.domElement.addEventListener("pointermove", (event: PointerEvent) => {
  if (!dragging) return;
  const dx = event.clientX - lastPointerX;
  const dy = event.clientY - lastPointerY;
  lastPointerX = event.clientX;
  lastPointerY = event.clientY;
  yaw -= dx * 0.003;
  pitch = Math.max(-1.35, Math.min(1.35, pitch - dy * 0.0025));
});
const stopDragging = (): void => { dragging = false; };
renderer.domElement.addEventListener("pointerup", stopDragging);
renderer.domElement.addEventListener("pointercancel", stopDragging);
renderer.domElement.addEventListener("lostpointercapture", stopDragging);

const forward = new Vector3();
const right = new Vector3();
const movement = new Vector3();
const renderFrame = (now: number): void => {
  const delta = Math.min((now - lastFrame) / 1000, 0.05);
  lastFrame = now;
  elapsed += delta;
  frameCount += 1;
  if (elapsed >= 0.5) {
    fps = Math.round(frameCount / elapsed);
    fpsReadout.textContent = `${fps} FPS`;
    elapsed = 0;
    frameCount = 0;
  }

  forward.set(-Math.sin(yaw), 0, -Math.cos(yaw));
  right.set(Math.cos(yaw), 0, -Math.sin(yaw));
  movement.set(0, 0, 0);
  if (keyState.has("w")) movement.add(forward);
  if (keyState.has("s")) movement.sub(forward);
  if (keyState.has("d")) movement.add(right);
  if (keyState.has("a")) movement.sub(right);
  if (keyState.has("e")) movement.y += 1;
  if (keyState.has("q")) movement.y -= 1;
  if (movement.lengthSq() > 0) {
    movement.normalize();
    const speed = keyState.has("shift") ? 150 : 35;
    camera.position.addScaledVector(movement, speed * delta);
  }

  citywideTerrainUpdate?.(camera,now);

  if(citywideRoadSurfaceStreamer){
    citywideRoadSurfaceStreamer.update(camera,now);
    const surfaceStats=citywideRoadSurfaceStreamer.getStats();
    if(surfaceStats.residentTiles>0&&!citywideRoadsActivated){
      citywideRoadsActivated=true;
      if(legacyRoadGroup){world.remove(legacyRoadGroup);disposeBuildingGroup(legacyRoadGroup);legacyRoadGroup=null;}
      previewStatus.roads=surfaceStats.residentTriangles.toLocaleString()+" terrain-conformed triangles / "+surfaceStats.residentTiles+" streamed tiles";
      refreshPreviewStatus();
    }else if(citywideRoadsActivated){
      previewStatus.roads=surfaceStats.residentTriangles.toLocaleString()+" terrain-conformed triangles / "+surfaceStats.residentTiles+" resident tiles / "+surfaceStats.inFlight+" loading";
      if(surfaceStats.failedTiles>0)previewStatus.roads+=" / "+surfaceStats.failedTiles+" failed";
    }
  }else if(citywideRoadStreamer){
    citywideRoadStreamer.update(camera,now);
    const roadStats=citywideRoadStreamer.getStats();
    if(roadStats.residentTiles>0&&!citywideRoadsActivated){
      citywideRoadsActivated=true;
      if(legacyRoadGroup){world.remove(legacyRoadGroup);disposeBuildingGroup(legacyRoadGroup);legacyRoadGroup=null;}
      previewStatus.roads=roadStats.residentFragments+" citywide OSM road fragments / "+roadStats.residentTiles+" streamed tiles";
      refreshPreviewStatus();
    }else if(citywideRoadsActivated){
      previewStatus.roads=roadStats.residentFragments+" citywide OSM road fragments / "+roadStats.residentTiles+" resident tiles / "+roadStats.skippedNoDataEdges+" NoData edges skipped";
      if(roadStats.failedTiles>0)previewStatus.roads+=" / "+roadStats.failedTiles+" failed";
    }
  }

  if(citywideResidentialEstimateStreamer){
    citywideResidentialEstimateStreamer.update(camera,now);
    const estimateStats=citywideResidentialEstimateStreamer.getStats();
    previewStatus.residential=estimateStats.residentFeatures+" approximate homes / "+estimateStats.estimatedResidentialMarkers+" estimated-residential markers / "+estimateStats.residentTiles+" streamed tiles · FEMA/NGA/ORNL (ODbL-1.0)";
    if(estimateStats.failedTiles>0)previewStatus.residential+=" / "+estimateStats.failedTiles+" failed";
    refreshPreviewStatus();
  }

  if(citywideWaterStreamer){
    citywideWaterStreamer.update(camera,now);
    const waterStats=citywideWaterStreamer.getStats();
    previewStatus.water=waterStats.residentFeatures+" water fragments / "+waterStats.residentTiles+" streamed tiles";
    if(waterStats.skippedTerrainPolygons>0)previewStatus.water+=" / "+waterStats.skippedTerrainPolygons+" terrain-unsupported";
    if(waterStats.failedTiles>0)previewStatus.water+=" / "+waterStats.failedTiles+" failed";
    refreshPreviewStatus();
  }

  if(citywideBridgeStreamer) citywideBridgeStreamer.update(camera,now);

  if(citywideGreenSpaceStreamer){
    citywideGreenSpaceStreamer.update(camera,now);
    const greenStats=citywideGreenSpaceStreamer.getStats();
    previewStatus.greenSpace=greenStats.residentFeatures+" green-space fragments / "+greenStats.residentTiles+" streamed tiles";
    if(greenStats.skippedTerrainPolygons>0)previewStatus.greenSpace+=" / "+greenStats.skippedTerrainPolygons+" terrain-unsupported";
    if(greenStats.failedTiles>0)previewStatus.greenSpace+=" / "+greenStats.failedTiles+" failed";
    refreshPreviewStatus();
  }

  if(citywideStreamer){
    citywideStreamer.update(camera,now);
    const stats=citywideStreamer.getStats();
    if(stats.residentTiles>0&&!citywideBuildingsActivated){
      citywideBuildingsActivated=true;
      if(legacyBuildingGroup){world.remove(legacyBuildingGroup);disposeBuildingGroup(legacyBuildingGroup);legacyBuildingGroup=null;}
      const markerCounts=stats.categoryMarkerCounts;
      previewStatus.buildings=stats.residentFeatures+" citywide footprints / "+stats.residentTiles+" streamed tiles / markers: "+markerCounts.residential+" residential, "+markerCounts.estimated_residential+" estimated residential, "+markerCounts.commercial+" commercial, "+markerCounts.civic+" civic, "+markerCounts.industrial+" industrial, "+markerCounts.mixed_use+" mixed-use, "+markerCounts.commercial_zoned+" commercial-zoned, "+markerCounts.industrial_zoned+" industrial-zoned, "+markerCounts.mixed_zoned+" mixed-zoned / "+stats.businessSemanticBuildings+" loaded classifications ("+stats.businessZonedBuildings+" with parcel zoning)";
      previewStatus.citywide="active / "+stats.residentTiles+" resident tiles / "+stats.inFlight+" loading";
      refreshPreviewStatus();
    }else if(citywideBuildingsActivated){
      const markerCounts=stats.categoryMarkerCounts;
      previewStatus.buildings=stats.residentFeatures+" citywide footprints / "+stats.residentTiles+" streamed tiles / markers: "+markerCounts.residential+" residential, "+markerCounts.estimated_residential+" estimated residential, "+markerCounts.commercial+" commercial, "+markerCounts.civic+" civic, "+markerCounts.industrial+" industrial, "+markerCounts.mixed_use+" mixed-use, "+markerCounts.commercial_zoned+" commercial-zoned, "+markerCounts.industrial_zoned+" industrial-zoned, "+markerCounts.mixed_zoned+" mixed-zoned / "+stats.businessSemanticBuildings+" loaded classifications ("+stats.businessZonedBuildings+" zoned)";
      previewStatus.citywide=stats.residentTiles+" resident / "+stats.inFlight+" loading / "+stats.failedTiles+" failed";
    }
  }

  const lookDirection = new Vector3(
    -Math.sin(yaw) * Math.cos(pitch),
    Math.sin(pitch),
    -Math.cos(yaw) * Math.cos(pitch),
  );
  camera.lookAt(camera.position.clone().add(lookDirection));
  positionReadout.textContent =
    `E ${camera.position.x.toFixed(1)} · U ${camera.position.y.toFixed(1)} · N ${(-camera.position.z).toFixed(1)}`;
  renderer.render(scene, camera);
  requestAnimationFrame(renderFrame);
};
requestAnimationFrame(renderFrame);

window.addEventListener("beforeunload", () => {
  resizeObserver.disconnect();
  citywideStreamer?.dispose();
  citywideRoadStreamer?.dispose();
  citywideRoadSurfaceStreamer?.dispose();
  citywideResidentialEstimateStreamer?.dispose();
  citywideGreenSpaceStreamer?.dispose();
  citywideWaterStreamer?.dispose();
  citywideBridgeStreamer?.dispose();
  renderer.dispose();
  world.traverse((object) => { if (object instanceof Mesh) { object.geometry.dispose(); const material=object.material; if(Array.isArray(material)) material.forEach((item)=>item.dispose()); else material.dispose(); } });
});
