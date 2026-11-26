<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { warpStyle, type LanternState, type Overlay } from '../lib/state';
  export let state: LanternState;
  export let send: (message: object) => void = () => {};
  let now = new Date();
  let overlayEl: HTMLImageElement;
  let overlaySrc = '';
  let handled = 0;

  onMount(() => {
    const timer = window.setInterval(() => now = new Date(), 1000);
    return () => window.clearInterval(timer);
  });

  const frame = () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));

  // Show a vision pattern; acknowledge only after it has been decoded and painted.
  async function showOverlay(overlay: Overlay) {
    if (!overlay || overlay.id === handled) return;
    const id = overlay.id;
    handled = id;
    overlaySrc = overlay.url;
    await tick();
    try { await overlayEl.decode(); } catch { /* acknowledge anyway; the backend validates captures */ }
    await frame();
    await frame();
    if (state.overlay?.id === id) send({ type: 'pattern_ack', id });
  }
  $: showOverlay(state.overlay ?? null);
</script>

<svelte:head><title>Lantern Display</title></svelte:head>
<main class="projection" style={`--fade-ms:${state.display.fade_ms}ms`}>
  <section class:visible={!state.blanked} class="projected-content">
    <div class="warp-surface" style={warpStyle(state.warp, state.display.width, state.display.height)}>
      {#if state.channel === 'clock'}
        <div class="clock-channel">
          <time>{now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</time>
          <p>{now.toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' })}</p>
        </div>
      {:else if state.channel === 'status'}
        <div class="status-channel">
          <span class="eyebrow">LANTERN / {state.pose ?? 'UNKNOWN'}</span>
          <strong>{state.state}</strong>
          <p>{Math.round(state.confidence * 100)}% surface confidence</p>
        </div>
      {:else if state.channel === 'calibration'}
        <div class="calibration-channel">
          <div class="grid"></div><div class="crosshair"></div>
          <span class="corner tl">1280 × 800</span><span class="corner br">LANTERN CALIBRATION</span>
        </div>
      {/if}
    </div>
  </section>
  <img bind:this={overlayEl} class="pattern-overlay" class:visible={!!state.overlay} src={overlaySrc || undefined} alt="" />
</main>
