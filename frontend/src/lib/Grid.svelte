<script>
  let { children } = $props();
</script>

<div>{@render children()}</div>

<style>
  div { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 24px 18px; }
  @media (max-width: 520px) { div { grid-template-columns: repeat(3, 1fr); gap: 18px 10px; } }
  @media (max-width: 350px) { div { grid-template-columns: repeat(2, 1fr); } }
</style>
