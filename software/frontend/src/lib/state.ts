export type Channel = 'clock' | 'status' | 'calibration';
export type SurfaceName = 'desk' | 'wall' | 'ceiling';
export type Surface = { channel: Channel; gravity_vector: number[] | null };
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

export type LanternState = {
  type: 'state';
  state: 'IDLE' | 'MOVING' | 'SETTLING' | 'DISPLAYING';
  moving: boolean;
  blanked: boolean;
  pose: SurfaceName | null;
  channel: Channel | null;
  confidence: number;
  surfaces: Record<SurfaceName, Surface>;
  display: { width: number; height: number; fade_ms: number };
  timestamp: string;
  imu?: ImuStatus;
};

export const initialState: LanternState = {
  type: 'state',
  state: 'IDLE',
  moving: false,
  blanked: true,
  pose: null,
  channel: null,
  confidence: 0,
  surfaces: {
    desk: { channel: 'clock', gravity_vector: null },
    wall: { channel: 'status', gravity_vector: null },
    ceiling: { channel: 'clock', gravity_vector: null }
  },
  display: { width: 1280, height: 800, fade_ms: 250 },
  timestamp: ''
  ,imu: {
    connected: false, model: 'MPU-6050', bus: 1, address: '0x68',
    accel_g: null, gyro_dps: null, sampled_at: null, error: null
  }
};

export function reduceLanternEvent(current: LanternState, event: LanternState): LanternState {
  if (event.type !== 'state') return current;
  return { ...current, ...event };
}
