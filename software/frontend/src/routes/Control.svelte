<script lang="ts">
  import type { Channel, LanternState, SurfaceName } from '../lib/state';
  export let state: LanternState;
  export let connected: boolean;
  let busy = false;
  let message = '';
  let enrollName = '';
  let enrollChannel: Channel = 'clock';
  let cameraUrl = '';
  const channels: Channel[] = ['clock', 'status', 'calibration'];
  $: surfaces = Object.keys(state.surfaces) as SurfaceName[];
  $: vision = state.vision;
  $: decision = vision?.last_decision;

  async function call(method: string, path: string, body?: object) {
    busy = true;
    message = '';
    try {
      const response = await fetch(path, {
        method, headers: body ? { 'Content-Type': 'application/json' } : undefined,
        body: body ? JSON.stringify(body) : undefined
      });
      if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        message = detail.detail ?? `${response.status} ${response.statusText}`;
        return null;
      }
      return await response.json();
    } catch (error) {
      message = String(error);
      return null;
    } finally { busy = false; }
  }
  const post = (path: string, body: object = {}) => call('POST', path, body);
  const settle = (pose: SurfaceName | 'unknown') => post('/api/simulate/pose', { pose });
  const move = () => post('/api/simulate/movement', { moving: true });
  const settleCamera = () => post('/api/simulate/settle');
  const assign = (surface: SurfaceName, channel: Channel) => call('PUT', `/api/surfaces/${surface}/channel`, { channel });
  async function scan() {
    const r = await post('/api/vision/scan');
    if (r) message = `Scan: ${r.plane.kind} at ${r.plane.axis_distance_m.toFixed(2)} m, ${r.correspondences} points, ${r.seconds.toFixed(1)} s`;
  }
  async function focus() {
    const r = await post('/api/vision/autofocus');
    if (r) message = `Focus: ${r.angle_deg.toFixed(1)}° after ${r.evaluations} frames`;
  }
  async function calibrate() {
    const r = await post('/api/vision/calibrate');
    if (r) message = `Calibration ${r.applied ? 'applied' : 'not applied'}: ${r.rms_normal_error_deg_before}° → ${r.rms_normal_error_deg_after}° over ${r.observations} scans`;
  }
  async function enroll() {
    const name = enrollName.trim().toLowerCase().replace(/\s+/g, '-');
    if (!name) { message = 'Name the surface first'; return; }
    if (await post('/api/vision/surfaces', { name, channel: enrollChannel })) enrollName = '';
  }
  const forget = (name: string) => call('DELETE', `/api/vision/surfaces/${name}`);
  const snapshot = () => cameraUrl = `/api/vision/camera.jpg?t=${Date.now()}`;
  const describe = (surface: SurfaceName) => {
    const v = state.surfaces[surface].vision;
    if (v) return `Camera · ${v.plane.kind} · ${v.distance_m.toFixed(2)} m${v.focus_deg != null ? ` · focus ${v.focus_deg.toFixed(1)}°` : ''}`;
    return state.surfaces[surface].gravity_vector ? 'IMU calibrated' : 'Not enrolled';
  };
</script>

<svelte:head><title>Lantern Control</title></svelte:head>
<main class="control-shell">
  <header>
    <div><span class="eyebrow">LANTERN V0.2</span><h1>Control</h1></div>
    <span class:online={connected} class="connection">{connected ? 'Live' : 'Reconnecting'}</span>
  </header>

  <section class="status-strip">
    <div><span>State</span><strong>{state.state.replace('_', ' ').toLowerCase()}</strong></div>
    <div><span>Surface</span><strong>{state.pose ?? '—'}</strong></div>
    <div><span>Channel</span><strong>{state.channel ?? 'Black'}</strong></div>
    <div><span>Confidence</span><strong>{Math.round(state.confidence * 100)}%</strong></div>
  </section>
  {#if message || state.error}<p class="notice">{message || state.error}</p>{/if}

  <section>
    <div class="section-heading"><div><span class="step">01</span><h2>Motion</h2></div><p>{state.motion_auto ? 'The IMU drives movement automatically.' : 'IMU auto-motion is off; simulate it here.'}</p></div>
    <div class="button-grid">
      <button class="danger" on:click={move} disabled={busy}>Grab / move → black</button>
      <button on:click={settleCamera} disabled={busy || !vision?.ready}>Settle → camera decides</button>
      {#each ['desk', 'wall', 'ceiling'] as surface}<button class="ghost" on:click={() => settle(surface)} disabled={busy}>Simulate {surface}</button>{/each}
      <button class="ghost" on:click={() => settle('unknown')} disabled={busy}>Unknown pose → black</button>
    </div>
  </section>

  <section>
    <div class="section-heading"><div><span class="step">02</span><h2>Vision</h2></div><p>Recognise the surface, square the image up and focus it.</p></div>
    <div class="telemetry vision-status">
      <span>Camera</span>
      <strong class:online={vision?.camera?.available}>{vision?.enabled ? (vision?.camera?.available ? `${vision.camera.driver} ${vision.camera.size.join('×')}` : `Unavailable${vision?.camera?.error ? `: ${vision.camera.error}` : ''}`) : 'Vision disabled'}</strong>
      <code>{vision?.busy ? vision.busy : 'idle'}</code>
      <span>Focus servo</span>
      <strong class:online={vision?.servo?.available}>{vision?.servo?.available ? `${vision.servo.driver}${vision.servo.angle_deg != null ? ` at ${vision.servo.angle_deg.toFixed(1)}°` : ''}` : 'None: manual focus'}</strong>
      <code>{vision?.enrolled?.length ?? 0} surfaces</code>
      <span>Rig calibration</span>
      <strong>{vision?.calibration?.last ? `${vision.calibration.last.rms_normal_error_deg_after}° residual` : 'Uncalibrated'}</strong>
      <code>{vision?.calibration?.observations ?? 0}/{vision?.calibration?.needed ?? 5} scans</code>
    </div>
    {#if decision}
      <div class="decision">
        <span>Last decision</span>
        <strong>{decision.surface ?? 'Unknown surface'} · {decision.method} · {Math.round(decision.confidence * 100)}%{decision.reused_calibration ? ' · reused calibration' : ''}</strong>
        <code>{decision.scan ? `${decision.scan.plane.kind} ${decision.scan.plane.axis_distance_m.toFixed(2)} m` : ''}{decision.keystone ? ` · ${decision.keystone.rect_size_m.map((v) => (v * 100).toFixed(0)).join('×')} cm` : ''}{decision.focus_deg != null ? ` · focus ${decision.focus_deg.toFixed(1)}°` : ''} · {decision.seconds.toFixed(1)} s</code>
      </div>
    {/if}
    <div class="button-grid">
      <button on:click={scan} disabled={busy || !vision?.ready}>Scan surface</button>
      <button on:click={focus} disabled={busy || !vision?.servo?.available}>Autofocus</button>
      <button on:click={calibrate} disabled={busy || (vision?.calibration?.observations ?? 0) < (vision?.calibration?.needed ?? 5)}>Self-calibrate rig</button>
      <button class="ghost" on:click={snapshot} disabled={busy || !vision?.ready}>Camera snapshot</button>
    </div>
    <form class="enroll" class:prompt={state.state === 'UNKNOWN_SURFACE'} on:submit|preventDefault={enroll}>
      <label>{state.state === 'UNKNOWN_SURFACE' ? 'New surface: name it' : 'Save the current surface as'}
        <input bind:value={enrollName} placeholder="e.g. bedroom-wall" maxlength="32" /></label>
      <select bind:value={enrollChannel}>{#each channels as channel}<option value={channel}>{channel}</option>{/each}</select>
      <button disabled={busy || !vision?.ready}>Save surface</button>
    </form>
    {#if cameraUrl}<img class="camera-preview" src={cameraUrl} alt="Camera view" />{/if}
  </section>

  <section>
    <div class="section-heading"><div><span class="step">03</span><h2>Surfaces</h2></div><p>Assignments persist in <code>config/lantern.yaml</code>.</p></div>
    <div class="surface-list">
      {#each surfaces as surface}
        <label><span><strong>{surface}</strong><small>{describe(surface)}</small></span>
          <span class="surface-actions">
            {#if state.surfaces[surface].vision}<button type="button" class="ghost" on:click={() => forget(surface)} disabled={busy}>Forget</button>{/if}
            <select value={state.surfaces[surface].channel} on:change={(e) => assign(surface, (e.currentTarget as HTMLSelectElement).value as Channel)}>
              {#each channels as channel}<option value={channel}>{channel}</option>{/each}
            </select>
          </span>
        </label>
      {/each}
    </div>
  </section>

  <section>
    <div class="section-heading"><div><span class="step">04</span><h2>Hardware telemetry</h2></div><p>Live MPU-6050 readings from I²C bus 1.</p></div>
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
