import { describe, expect, it } from 'vitest';
import { initialState, reduceLanternEvent } from './state';

describe('reduceLanternEvent', () => {
  it('updates live IMU telemetry', () => {
    const state = reduceLanternEvent(initialState, {
      ...initialState,
      imu: {
        connected: true, model: 'MPU-6050', bus: 1, address: '0x68',
        accel_g: { x: 0.1, y: 0.2, z: 0.9 }, gyro_dps: { x: 1, y: 2, z: 3 },
        sampled_at: '2026-09-01T00:00:00Z', error: null
      }
    });
    expect(state.imu?.connected).toBe(true);
    expect(state.imu?.gyro_dps?.z).toBe(3);
  });

  it('keeps the display black while moving', () => {
    const state = reduceLanternEvent(initialState, {
      type: 'state', state: 'MOVING', moving: true, blanked: true,
      pose: null, channel: null, confidence: 0,
      surfaces: initialState.surfaces, display: initialState.display,
      timestamp: '2026-08-15T00:00:00Z'
    });
    expect(state.blanked).toBe(true);
    expect(state.state).toBe('MOVING');
  });

  it('shows the selected channel after a known pose settles', () => {
    const state = reduceLanternEvent(initialState, {
      type: 'state', state: 'DISPLAYING', moving: false, blanked: false,
      pose: 'desk', channel: 'clock', confidence: 0.97,
      surfaces: initialState.surfaces, display: initialState.display,
      timestamp: '2026-08-15T00:00:00Z'
    });
    expect(state.blanked).toBe(false);
    expect(state.pose).toBe('desk');
    expect(state.channel).toBe('clock');
  });
});
