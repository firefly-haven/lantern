<script lang="ts">
  import { onMount } from 'svelte';
  import type { LanternState } from '../lib/state';
  export let state: LanternState;
  let now = new Date();
  onMount(() => {
    const timer = window.setInterval(() => now = new Date(), 1000);
    return () => window.clearInterval(timer);
  });
</script>

<svelte:head><title>Lantern Display</title></svelte:head>
<main class="projection" style={`--fade-ms:${state.display.fade_ms}ms`}>
  <section class:visible={!state.blanked} class="projected-content">
    {#if state.channel === 'clock'}
      <div class="clock-channel">
        <time>{now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</time>
        <p>{now.toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' })}</p>
      </div>
    {:else if state.channel === 'status'}
      <div class="status-channel">
        <span class="eyebrow">LANTERN / {state.pose ?? 'UNKNOWN'}</span>
        <strong>{state.state}</strong>
        <p>{Math.round(state.confidence * 100)}% pose confidence</p>
      </div>
    {:else if state.channel === 'calibration'}
      <div class="calibration-channel">
        <div class="grid"></div><div class="crosshair"></div>
        <span class="corner tl">1280 × 800</span><span class="corner br">LANTERN CALIBRATION</span>
      </div>
    {/if}
  </section>
</main>
