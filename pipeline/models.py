"""
统一数据结构定义 (Pydantic v2) — v3.1 (14点全局标定 + 1:1米制几何)
"""
from typing import List, Optional, Literal, Dict, Any
from pydantic import BaseModel, Field


class CalibrationFile(BaseModel):
    sceneId: str
    videoFile: str
    resolution: List[int] = Field(min_length=2, max_length=2)
    homography: List[List[float]] = Field(min_length=3, max_length=3)
    imagePoints: Optional[List[List[float]]] = None
    groundPointsMeters: Optional[List[List[float]]] = None
    camera: Optional[Dict[str, Any]] = None
    geometry: Optional[Dict[str, Any]] = None
    reprojErrorPx: Optional[Dict[str, float]] = None
    groundHomographyErrM: Optional[Dict[str, float]] = None


class CanopyConfig(BaseModel):
    w: float
    d: float
    h: float
    cx: float = 0.0
    cy: float = 4.5
    cz: float = 0.0
    accent: str = "#dc2626"


class IslandConfig(BaseModel):
    x: float
    z: float
    len: float = 5.2
    width: float = 1.3
    pillarZ: float = 0.11
    frontArchZ: float = 2.05


class StoreConfig(BaseModel):
    x: float
    z: float
    w: float
    h: float
    d: float
    labelColor: str = "#38bdf8"


class CameraPreset(BaseModel):
    pos: List[float] = Field(min_length=3, max_length=3)
    target: List[float] = Field(min_length=3, max_length=3)
    fov: float = 48.0


class CamerasConfig(BaseModel):
    ipc: CameraPreset
    sr: CameraPreset
    top: CameraPreset


class TrackConfig(BaseModel):
    id: str
    kind: Literal["vehicle", "pedestrian"]
    subKind: Literal["car", "suv", "pickup", "tanker", "van", "motorcycle", "ev", "staff", "customer"]
    pts: List[List[float]] = Field(description="[[tSec, xMeters, zMeters, headingDeg], ...]")


class ScenePackage(BaseModel):
    id: str
    name: str
    description: str = ""
    sourceMode: Literal["yolo-bytetrack", "mog2-test", "template"] = "yolo-bytetrack"
    videoFile: Optional[str] = None
    videoUrl: Optional[str] = None
    duration: float = Field(gt=0)
    canopy: CanopyConfig
    islands: List[IslandConfig]
    store: Optional[StoreConfig] = None
    cameras: CamerasConfig
    tracks: List[TrackConfig]
