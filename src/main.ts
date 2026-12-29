import "./style.css";
import {
  AmbientLight,
  Color,
  DirectionalLight,
  Fog,
  Group,
  LineSegments,
  Mesh,
  MeshStandardMaterial,
  PerspectiveCamera,
  Scene,
  WebGLRenderer,
  Vector3,
} from "three";
import { createGatewayArchGeometry } from "./world/gatewayArchGeometry";
import { worldLightingAt } from "./world/WorldClock";
import { createBuildingPreview } from "./world/buildingPreview";
import { createRoadPreview } from "./world/roadPreview";
import { createTerrainPreview, type TerrainHeightSampler } from "./world/terrainPreview";
import { loadLocalMapAssets } from "./world/mapAssets";
import { loadCitywideTerrain } from "./world/citywideAssets";
import { CitywideBuildingTileStreamer, loadCitywideBuildingTileIndex } from "./world/citywideBuildingTiles";
import { CitywideRoadTileStreamer, loadCitywideRoadTileIndex } from "./world/citywideRoadTiles";

const root = document.querySelector<HTMLElement>("#scene-root");
const positionReadout = document.querySelector<HTMLElement>("#position-readout");
const fpsReadout = document.querySelector<HTMLElement>("#fps-readout");
const dataStatus = document.querySelector<HTMLElement>("#data-status");
const timeInput = document.querySelector<HTMLInputElement>("#time-of-day");
const timeLabel = document.querySelector<HTMLOutputElement>("#time-label");
if (!root || !positionReadout || !fpsReadout || !dataStatus || !timeInput || !timeLabel) {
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

const archMaterial = new MeshStandardMaterial({
  color: 0xc4c9c8,
  metalness: 0.62,
  roughness: 0.34,
});
const arch = new Mesh(createGatewayArchGeometry(), archMaterial);
arch.name = "gateway-arch-design-reference";
world.add(arch);

const previewStatus = { terrain:"loading", buildings:"loading", roads:"loading", citywide:"loading" };
const refreshPreviewStatus = ():void => { dataStatus.textContent="Terrain: "+previewStatus.terrain+" · Buildings: "+previewStatus.buildings+" · Roads: "+previewStatus.roads+" · Citywide: "+previewStatus.citywide; };
let citywideStreamer: CitywideBuildingTileStreamer | null = null;
let citywideRoadStreamer: CitywideRoadTileStreamer | null = null;
let legacyBuildingGroup: Group | null = null;
let legacyRoadGroup: Group | null = null;
let citywideBuildingsActivated = false;
let citywideRoadsActivated = false;
const disposeBuildingGroup = (group: Group):void => {
 group.traverse(object => {
  if (object instanceof Mesh || object instanceof LineSegments) {
   object.geometry.dispose();
   const materials=Array.isArray(object.material)?object.material:[object.material];
   materials.forEach(material=>material.dispose());
  }
 });
};
const compositeTerrainSampler = (downtown:TerrainHeightSampler, citywide:TerrainHeightSampler | null):TerrainHeightSampler => (east,north) => {
 const outside=(error:unknown):boolean => error instanceof Error && error.message.includes("outside the preview grid");
 try { const high=downtown(east,north); if(high!==null)return high; } catch(error) { if(!outside(error))throw error; }
 if(!citywide)return null;
 try { return citywide(east,north); } catch(error) { if(outside(error))return null; throw error; }
};
const loadLocalWorld = async ():Promise<void> => {
 const assets=await loadLocalMapAssets();
 const [citywideTerrain,indexResult,roadIndexResult]=await Promise.all([
  loadCitywideTerrain().catch((error:unknown)=>{console.warn("Citywide terrain unavailable; retaining downtown terrain.",error);return null;}),
  loadCitywideBuildingTileIndex().catch((error:unknown)=>{console.warn("Citywide building tiles unavailable; retaining downtown buildings.",error);return null;}),
  loadCitywideRoadTileIndex().catch((error:unknown)=>{console.warn("Citywide OSM road tiles unavailable; retaining downtown roads.",error);return null;}),
 ]);
 let citywideIndex=indexResult;
 let citywideRoadIndex=roadIndexResult;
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
 if(citywideRoadIndex&&citywideTerrain&&citywideIndex){
  const [roadAnchorEast,roadAnchorNorth]=citywideRoadIndex.preview_frame.anchor_projected_m;
  const [buildingAnchorEast,buildingAnchorNorth]=citywideIndex.preview_frame.anchor_projected_m;
  if(citywideRoadIndex.tile_size_m!==citywideIndex.tile_size_m
      ||Math.abs(roadAnchorEast-buildingAnchorEast)>0.01
      ||Math.abs(roadAnchorNorth-buildingAnchorNorth)>0.01){
    console.error("Citywide OSM roads and building tiles use different projected frames; disabling citywide roads.");
    citywideRoadIndex=null;
  }
 }else if(citywideRoadIndex){
  console.warn("Citywide OSM roads require the matching citywide terrain/building frame; retaining downtown roads.");
  citywideRoadIndex=null;
 }
 if(citywideTerrain)world.add(citywideTerrain.group);
 const terrain=createTerrainPreview(assets.terrainHeader,assets.terrainElevations,citywideTerrain?-8.45:-8.5);
 world.add(terrain.group);
 const terrainSampler=compositeTerrainSampler(terrain.sampleHeight,citywideTerrain?.sampleHeight??null);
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
 if(citywideIndex&&citywideTerrain){
  citywideStreamer=new CitywideBuildingTileStreamer(world,citywideIndex,terrainSampler,-8.5,citywideTerrain.minElevation,citywideTerrain.maxElevation);
  previewStatus.citywide=citywideIndex.tiles.length+" building tiles indexed; streaming near camera";
 }else previewStatus.citywide="citywide building package unavailable";
 if(citywideRoadIndex&&citywideTerrain){
  citywideRoadStreamer=new CitywideRoadTileStreamer(world,citywideRoadIndex,terrainSampler,-8.5,citywideTerrain.minElevation,citywideTerrain.maxElevation);
  previewStatus.roads+=" / "+citywideRoadIndex.summary.source_way_count+" OSM ways indexed";
 }
 refreshPreviewStatus();
 console.info("Loaded local STL map snapshot.",assets.manifest.summary);
};
void loadLocalWorld().catch((error:unknown)=>{previewStatus.terrain="map assets unavailable";previewStatus.buildings="not loaded";previewStatus.roads="not loaded";previewStatus.citywide="not loaded";refreshPreviewStatus();console.error("Unable to load locally generated STL map assets.",error);});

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

  if(citywideRoadStreamer){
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

  if(citywideStreamer){
    citywideStreamer.update(camera,now);
    const stats=citywideStreamer.getStats();
    if(stats.residentTiles>0&&!citywideBuildingsActivated){
      citywideBuildingsActivated=true;
      if(legacyBuildingGroup){world.remove(legacyBuildingGroup);disposeBuildingGroup(legacyBuildingGroup);legacyBuildingGroup=null;}
      previewStatus.buildings=stats.residentFeatures+" citywide footprints / "+stats.residentTiles+" streamed tiles";
      previewStatus.citywide="active / "+stats.residentTiles+" resident tiles / "+stats.inFlight+" loading";
      refreshPreviewStatus();
    }else if(citywideBuildingsActivated){
      previewStatus.buildings=stats.residentFeatures+" citywide footprints / "+stats.residentTiles+" streamed tiles";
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
  renderer.dispose();
  world.traverse((object) => { if (object instanceof Mesh) { object.geometry.dispose(); const material=object.material; if(Array.isArray(material)) material.forEach((item)=>item.dispose()); else material.dispose(); } });
});
