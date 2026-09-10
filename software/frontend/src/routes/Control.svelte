<script lang="ts">
  import type { Channel, LanternState, SurfaceName } from '../lib/state';
  export let state: LanternState;
  export let connected: boolean;
  let busy = false;
  const surfaces: SurfaceName[] = ['desk', 'wall', 'ceiling'];
  const channels: Channel[] = ['clock', 'status', 'calibration'];

  async function post(path: string, body: object) {
    busy = true;
    try { await fetch(path, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body) }); }
    finally { busy = false; }
  }
  async function settle(pose: SurfaceName | 'unknown') { await post('/api/simulate/pose', { pose }); }
  async function move() { await post('/api/simulate/movement', { moving: true }); }
  async function assign(surface: SurfaceName, channel: Channel) {
    busy = true;
    try { await fetch(`/api/surfaces/${surface}/channel`, { method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ channel }) }); }
    finally { busy = false; }
  }
</script>

<svelte:head><title>Lantern Control</title></svelte:head>
<main class="control-shell">
  <header>
    <div><span class="eyebrow">LANTERN V0.1</span><h1>Control</h1></div>
    <span class:online={connected} class="connection">{connected ? 'Live' : 'Reconnecting'}</span>
  </header>

  <section class="status-strip">
    <div><span>State</span><strong>{state.state}</strong></div>
    <div><span>Pose</span><strong>{state.pose ?? '—'}</strong></div>
    <div><span>Channel</span><strong>{state.channel ?? 'Black'}</strong></div>
    <div><span>Confidence</span><strong>{Math.round(state.confidence * 100)}%</strong></div>
  </section>

  <section>
    <div class="section-heading"><div><span class="step">01</span><h2>Simulate motion</h2></div><p>Exercise the complete flow before connecting an IMU.</p></div>
    <div class="button-grid">
      <button class="danger" on:click={move} disabled={busy}>Grab / move → black</button>
      {#each surfaces as surface}<button on:click={() => settle(surface)} disabled={busy}>Settle at {surface}</button>{/each}
      <button class="ghost" on:click={() => settle('unknown')} disabled={busy}>Unknown pose → black</button>
    </div>
  </section>

  <section>
    <div class="section-heading"><div><span class="step">02</span><h2>Surface channels</h2></div><p>Assignments persist in <code>config/lantern.yaml</code>.</p></div>
    <div class="surface-list">
      {#each surfaces as surface}
        <label><span><strong>{surface}</strong><small>{state.surfaces[surface].gravity_vector ? 'Calibrated' : 'Awaiting IMU calibration'}</small></span>
          <select value={state.surfaces[surface].channel} on:change={(e) => assign(surface, (e.currentTarget as HTMLSelectElement).value as Channel)}>
            {#each channels as channel}<option value={channel}>{channel}</option>{/each}
          </select>
        </label>
      {/each}
    </div>
  </section>

  <section>
    <div class="section-heading"><div><span class="step">03</span><h2>Hardware telemetry</h2></div><p>Live MPU-6050 readings from I²C bus 1.</p></div>
    <div class="telemetry">
      <span>IMU</span>
      <strong class:online={state.imu?.connected}>{state.imu?.connected ? `${state.imu.model} connected at ${state.imu.address}` : `Disconnected${state.imu?.error ? `: ${state.imu.error}` : ''}`}</strong>
      {#if state.imu?.accel_g && state.imu?.gyro_dps}
        <code>ACCEL g&nbsp; X {state.imu.accel_g.x.toFixed(2)}&nbsp; Y {state.imu.accel_g.y.toFixed(2)}&nbsp; Z {state.imu.accel_g.z.toFixed(2)}<br>GYRO °/s&nbsp; X {state.imu.gyro_dps.x.toFixed(1)}&nbsp; Y {state.imu.gyro_dps.y.toFixed(1)}&nbsp; Z {state.imu.gyro_dps.z.toFixed(1)}</code>
      {:else}
        <code>Awaiting samples</code>
      {/if}
    </div>
  </section>
</main>
