<script lang="ts">
  import { onMount } from 'svelte';
  import Control from './routes/Control.svelte';
  import Display from './routes/Display.svelte';
  import { initialState, reduceLanternEvent, type LanternState } from './lib/state';

  let lantern: LanternState = initialState;
  let connected = false;
  const isControl = window.location.pathname.startsWith('/control');

  onMount(() => {
    let socket: WebSocket;
    let timer: number;
    const connect = () => {
      const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
      socket = new WebSocket(`${protocol}//${location.host}/ws`);
      socket.onopen = () => connected = true;
      socket.onmessage = (message) => lantern = reduceLanternEvent(lantern, JSON.parse(message.data));
      socket.onclose = () => { connected = false; timer = window.setTimeout(connect, 1000); };
    };
    connect();
    const telemetryTimer = window.setInterval(async () => {
      if (!isControl) return;
      try {
        const response = await fetch('/api/state');
        if (response.ok) lantern = reduceLanternEvent(lantern, await response.json());
      } catch { /* WebSocket connection indicator reports outages. */ }
    }, 500);
    return () => { window.clearTimeout(timer); window.clearInterval(telemetryTimer); socket?.close(); };
  });
</script>

{#if isControl}
  <Control state={lantern} {connected} />
{:else}
  <Display state={lantern} />
{/if}
