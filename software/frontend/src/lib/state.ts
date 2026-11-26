export type Channel = 'clock' | 'status' | 'calibration';
export type SurfaceName = string;
export type KeystoneInfo = {
  css: string;
  homography?: number[][];
  rect_size_m: number[];
  up_source: 'gravity' | 'projector';
  coverage: number;
};
export type PlaneInfo = { kind: string; axis_distance_m: number; rms_mm: number; inlier_ratio: number };
export type SurfaceVision = {
  keystone: KeystoneInfo;
  plane: PlaneInfo;
  distance_m: number;
  focus_deg: number | null;
  updated: string;
};
export type Surface = { channel: Channel; gravity_vector: number[] | null; vision?: SurfaceVision };
export type Vector3 = { x: number; y: number; z: number };
export type ImuStatus = {
  connected: boolean;
  model: string;
  bus: number;
  address: string;
  accel_g: Vector3 | null;
  gyro_dps: Vector3 | null;
  sampled_at: string | null;
  error: string | null;
};
export type Overlay = { id: number; pattern: string; url: string } | null;
export type Decision = {
  surface: string | null;
  confidence: number;
  method: string;
  keystone: KeystoneInfo | null;
  focus_deg: number | null;
  reused_calibration: boolean;
  scan: { plane: PlaneInfo; correspondences: number; seconds: number } | null;
  seconds: number;
};
export type VisionStatus = {
  enabled: boolean;
  ready: boolean;
  busy?: string | null;
  camera?: { available: boolean; driver: string; size: number[]; error: string | null };
  servo?: { available: boolean; angle_deg: number | null; driver: string };
  enrolled?: string[];
  pending_enrollment?: boolean;
  last_decision?: Decision | null;
  last_error?: string | null;
  calibration?: {
    observations: number;
    needed: number;
    last: { rms_normal_error_deg_before: number; rms_normal_error_deg_after: number; at: string } | null;
  };
};

export type LanternState = {
  type: 'state';
  state: 'IDLE' | 'MOVING' | 'SETTLING' | 'SCANNING' | 'DISPLAYING' | 'UNKNOWN_SURFACE' | 'ENROLLING' | 'VISION_ERROR';
  moving: boolean;
  blanked: boolean;
  pose: SurfaceName | null;
  channel: Channel | null;
  confidence: number;
  warp?: string | null;
  overlay?: Overlay;
  error?: string | null;
  surfaces: Record<SurfaceName, Surface>;
  display: { width: number; height: number; fade_ms: number };
  timestamp: string;
  imu?: ImuStatus;
  vision?: VisionStatus;
  motion_auto?: boolean;
};

export const initialState: LanternState = {
  type: 'state',
  state: 'IDLE',
  moving: false,
  blanked: true,
  pose: null,
  channel: null,
  confidence: 0,
  warp: null,
  overlay: null,
  error: null,
  surfaces: {
    desk: { channel: 'clock', gravity_vector: null },
    wall: { channel: 'status', gravity_vector: null },
    ceiling: { channel: 'clock', gravity_vector: null }
  },
  display: { width: 1280, height: 800, fade_ms: 250 },
  timestamp: '',
  imu: {
    connected: false, model: 'MPU-6050', bus: 1, address: '0x68',
    accel_g: null, gyro_dps: null, sampled_at: null, error: null
  },
  vision: { enabled: false, ready: false }
};

export function reduceLanternEvent(current: LanternState, event: LanternState): LanternState {
  if (event.type !== 'state') return current;
  return { ...current, ...event };
}

/** Content box style: plain box without a keystone, otherwise the homography as a CSS matrix3d. */
export function warpStyle(warp: string | null | undefined, width: number, height: number): string {
  const size = `width:${width}px;height:${height}px;`;
  return warp ? `${size}transform-origin:0 0;transform:${warp};` : size;
}
