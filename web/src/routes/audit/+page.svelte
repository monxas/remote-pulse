<script lang="ts">
  import { Loader2, ListTree, Download, ChevronDown } from '@lucide/svelte';
  import { page } from '$app/state';
  import { goto } from '$app/navigation';
  import { resolve } from '$app/paths';
  import { SvelteURLSearchParams } from 'svelte/reactivity';
  import { Button } from '#lib/components/ui/button/index.ts';
  import { Card, CardContent } from '#lib/components/ui/card/index.ts';
  import { Input } from '#lib/components/ui/input/index.ts';
  import { cn } from '#lib/utils.ts';
  import LiveBadge from '#lib/components/app/LiveBadge.svelte';
  import AuditEvent from '#lib/components/app/AuditEvent.svelte';
  import PullToRefresh from '#lib/components/app/PullToRefresh.svelte';
  import SavedViewsSwitcher from '#lib/components/app/SavedViewsSwitcher.svelte';
  import { createAuditQuery, createStatsQuery } from '#lib/queries/index.ts';
  import { runeReadable } from '#lib/queries/reactive.svelte.ts';
  import { getLiveStream } from '#lib/queries/live-context.ts';
  import {
    ALL_AUDIT_ACTIONS,
    buildAuditExportUrl,
    type AuditAction,
    type AuditQueryParams,
    type AuditTargetType,
  } from '#lib/api.ts';
  import {
    CLEAR_FILTERS_PATCH,
    RANGES,
    paramsFromSearch,
    sortActionsByFrequency,
    type Range,
  } from './audit-filters';

  const live = getLiveStream();

  const params: AuditQueryParams = $derived(paramsFromSearch(page.url.searchParams));

  const audit = createAuditQuery(runeReadable(() => params));

  // Pull the audit-action frequency counts from the stats endpoint
  // (v1.0.15) so the action filter chips below sort with the most-used
  // actions first. We deliberately pin the range to 30d rather than
  // mirroring the current filter range, so the chip ordering stays
  // stable as the operator changes the range — otherwise switching
  // 24h <-> 30d would reorder pills mid-pick.
  const actionCountStats = createStatsQuery(runeReadable(() => '30d' as const));
  const actionCounts = $derived<Record<string, number>>(
    Object.fromEntries(
      ($actionCountStats.data?.audit_summary.by_action ?? []).map((e) => [e.action, e.count]),
    ),
  );
  /** Sorted copy of ALL_AUDIT_ACTIONS: highest count first, ties broken
   * alphabetically. Actions with zero recorded events fall to the end
   * but stay alphabetical among themselves — so an operator new to the
   * fleet sees a stable list and an operator with months of history
   * sees their actual hot path first. */
  const sortedActions = $derived(sortActionsByFrequency(ALL_AUDIT_ACTIONS, actionCounts));
  const events = $derived($audit.data?.pages.flatMap((p) => p.events) ?? []);
  // ``total`` is consistent across pages (per server contract); use the
  // first page's count so the displayed total doesn't bounce as the user
  // pages.
  const total = $derived($audit.data?.pages[0]?.total ?? 0);

  // Mirror the URL into local state so we can debounce typing; the two
  // directions are independent, hence not a writable-derived candidate.
  // eslint-disable-next-line svelte/prefer-writable-derived
  let actorLocal = $state('');
  $effect(() => {
    actorLocal = page.url.searchParams.get('actor') ?? '';
  });
  let actorTimer: ReturnType<typeof setTimeout> | null = null;

  function updateUrl(patch: Record<string, string | string[] | null>): void {
    const next = new SvelteURLSearchParams(page.url.search);
    for (const [k, v] of Object.entries(patch)) {
      next.delete(k);
      if (Array.isArray(v)) {
        for (const item of v) next.append(k, item);
      } else if (v !== null && v !== '') {
        next.set(k, v);
      }
    }
    const qs = next.toString();
    const target = `${resolve('audit')}${qs ? `?${qs}` : ''}` as `/${string}`;
    // eslint-disable-next-line svelte/no-navigation-without-resolve
    void goto(target, { reset: false, replace: true });
  }

  function toggleAction(a: AuditAction): void {
    const current = page.url.searchParams.getAll('action');
    const next = current.includes(a) ? current.filter((x) => x !== a) : [...current, a];
    updateUrl({ action: next });
  }

  function onActorInput(e: Event): void {
    actorLocal = (e.target as HTMLInputElement).value;
    if (actorTimer !== null) clearTimeout(actorTimer);
    actorTimer = setTimeout(() => updateUrl({ actor: actorLocal || null }), 250);
  }

  const selectedActions = $derived(page.url.searchParams.getAll('action'));
  const selectedTarget = $derived(page.url.searchParams.get('target_type') ?? '');
  const range = $derived((page.url.searchParams.get('range') ?? '7d') as Range);
  const since = $derived(page.url.searchParams.get('since') ?? '');
  const until = $derived(page.url.searchParams.get('until') ?? '');

  // Mirror action_prefix into local state so we can debounce typing.
  // eslint-disable-next-line svelte/prefer-writable-derived
  let actionPrefixLocal = $state('');
  $effect(() => {
    actionPrefixLocal = page.url.searchParams.get('action_prefix') ?? '';
  });
  let actionPrefixTimer: ReturnType<typeof setTimeout> | null = null;
  function onActionPrefixInput(e: Event): void {
    actionPrefixLocal = (e.target as HTMLInputElement).value;
    if (actionPrefixTimer !== null) clearTimeout(actionPrefixTimer);
    actionPrefixTimer = setTimeout(
      () => updateUrl({ action_prefix: actionPrefixLocal || null }),
      250,
    );
  }

  const ranges = RANGES;

  const targetTypes: ReadonlyArray<{ value: AuditTargetType | ''; label: string }> = [
    { value: '', label: 'Any target' },
    { value: 'command', label: 'Command' },
    { value: 'host', label: 'Host' },
    { value: 'enrollment', label: 'Enrollment' },
    { value: 'user', label: 'User' },
    { value: 'group', label: 'Group' },
  ];

  function clearFilters(): void {
    actorLocal = '';
    actionPrefixLocal = '';
    updateUrl(CLEAR_FILTERS_PATCH);
  }

  // Export dropdown — admin-only on the backend; non-admins will see 403 in
  // the toast. We keep the UI uniform so admins on shared dashboards don't
  // have to refresh after a role change.
  let exportOpen = $state(false);

  function exportHref(format: 'csv' | 'json'): string {
    return buildAuditExportUrl(params, format);
  }
</script>

<svelte:head>
  <title>Audit · Remote-Pulse</title>
</svelte:head>

<PullToRefresh onRefresh={() => $audit.refetch()}>
  <section class="space-y-6">
    <header class="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 class="text-2xl font-bold tracking-tight">Audit log</h1>
        <p class="text-muted text-sm">Every state-changing event in the system, append-only.</p>
      </div>
      <div class="flex items-center gap-2">
        {#if live}
          <LiveBadge state={live.state} />
        {/if}
        <div class="relative">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onclick={() => (exportOpen = !exportOpen)}
            aria-haspopup="menu"
            aria-expanded={exportOpen}
            data-testid="audit-export-button"
          >
            <Download class="size-4" aria-hidden="true" />
            Export
            <ChevronDown class="size-3.5" aria-hidden="true" />
          </Button>
          {#if exportOpen}
            <!-- Click-away handler closes the menu when interacting elsewhere. -->
            <button
              type="button"
              class="fixed inset-0 z-10 cursor-default"
              aria-hidden="true"
              tabindex="-1"
              onclick={() => (exportOpen = false)}
            ></button>
            <div
              role="menu"
              class="border-border-default bg-elevated absolute right-0 z-20 mt-1 w-40 overflow-hidden rounded-md border shadow-lg"
            >
              <!-- The href targets the backend export endpoint directly (out of SvelteKit's router). -->
              <!-- eslint-disable svelte/no-navigation-without-resolve -->
              <a
                role="menuitem"
                href={exportHref('csv')}
                download
                data-testid="audit-export-csv"
                class="hover:bg-subtle block px-3 py-2 text-sm"
                onclick={() => (exportOpen = false)}
              >
                Export as CSV
              </a>

              <a
                role="menuitem"
                href={exportHref('json')}
                download
                data-testid="audit-export-json"
                class="hover:bg-subtle block px-3 py-2 text-sm"
                onclick={() => (exportOpen = false)}
              >
                Export as JSON
              </a>

              <!-- eslint-enable svelte/no-navigation-without-resolve -->
            </div>
          {/if}
        </div>
      </div>
    </header>

    <SavedViewsSwitcher scope="audit" />

    <div class="border-border-default bg-elevated space-y-3 rounded-lg border p-3">
      <div class="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <label class="block space-y-1">
          <span class="text-muted text-xs font-medium">Actor</span>
          <Input
            value={actorLocal}
            oninput={onActorInput}
            placeholder="alice@example.com"
            aria-label="Actor filter"
            data-testid="audit-actor-filter"
          />
        </label>
        <label class="block space-y-1">
          <span class="text-muted text-xs font-medium">Action prefix</span>
          <Input
            value={actionPrefixLocal}
            oninput={onActionPrefixInput}
            placeholder="settings."
            aria-label="Action prefix filter"
            data-testid="audit-action-prefix-filter"
          />
        </label>
        <label class="block space-y-1">
          <span class="text-muted text-xs font-medium">Target type</span>
          <select
            value={selectedTarget}
            onchange={(e) =>
              updateUrl({ target_type: (e.target as HTMLSelectElement).value || null })}
            class="border-border-default bg-base text-default focus-visible:ring-ring h-11 w-full rounded-md border px-2 text-sm focus-visible:ring-2 focus-visible:outline-none sm:h-9"
          >
            {#each targetTypes as t (t.value)}
              <option value={t.value}>{t.label}</option>
            {/each}
          </select>
        </label>
        <div class="space-y-1">
          <span class="text-muted text-xs font-medium">Range</span>
          <div
            class="border-border-default flex min-h-11 items-center gap-1 rounded-md border p-0.5 sm:h-9 sm:min-h-0"
          >
            {#each ranges as r (r.value)}
              <button
                type="button"
                onclick={() => updateUrl({ range: r.value })}
                class={cn(
                  'min-h-11 flex-1 rounded-sm px-2 py-1 text-xs font-medium transition-colors sm:min-h-0',
                  range === r.value
                    ? 'bg-accent-bg text-accent-text'
                    : 'text-muted hover:bg-subtle',
                )}
                aria-pressed={range === r.value}
              >
                {r.label}
              </button>
            {/each}
          </div>
        </div>
      </div>

      {#if range === 'custom'}
        <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <label class="block space-y-1">
            <span class="text-muted text-xs font-medium">Since (ISO 8601)</span>
            <Input
              value={since}
              oninput={(e) => updateUrl({ since: (e.target as HTMLInputElement).value || null })}
              placeholder="2026-01-01T00:00:00Z"
              aria-label="Since"
            />
          </label>
          <label class="block space-y-1">
            <span class="text-muted text-xs font-medium">Until (ISO 8601)</span>
            <Input
              value={until}
              oninput={(e) => updateUrl({ until: (e.target as HTMLInputElement).value || null })}
              placeholder="2026-01-31T23:59:59Z"
              aria-label="Until"
            />
          </label>
        </div>
      {/if}

      <div class="flex flex-wrap items-center gap-2" data-testid="audit-action-chips">
        <span class="text-muted text-xs font-medium">Actions</span>
        {#each sortedActions as a (a)}
          {@const on = selectedActions.includes(a)}
          {@const count = actionCounts[a] ?? 0}
          <button
            type="button"
            onclick={() => toggleAction(a)}
            class={cn(
              'inline-flex min-h-11 items-center gap-1 rounded-full border px-2.5 py-0.5 font-mono text-xs transition-colors sm:min-h-0',
              on
                ? 'border-accent bg-accent-bg text-accent-text'
                : 'border-border-default text-muted hover:bg-subtle',
            )}
            aria-pressed={on}
            data-action={a}
            data-count={count}
          >
            <span>{a}</span>
            {#if count > 0}
              <span class="bg-subtle/60 text-muted rounded-sm px-1 text-[10px] tabular-nums">
                {count}
              </span>
            {/if}
          </button>
        {/each}
      </div>

      <div class="flex items-center justify-between">
        <button
          type="button"
          class="text-accent-text inline-flex min-h-11 items-center text-xs underline-offset-4 hover:underline sm:min-h-0"
          onclick={clearFilters}
        >
          Clear filters
        </button>

        <span class="text-muted text-xs" data-testid="audit-count">
          {#if $audit.isPending && !$audit.data}
            Loading…
          {:else}
            Showing {events.length} of {total} events
          {/if}
        </span>
      </div>
    </div>

    {#if $audit.isPending && !$audit.data}
      <div class="space-y-2" aria-busy="true">
        {#each [0, 1, 2, 3] as i (i)}
          <div class="bg-subtle h-12 animate-pulse rounded-md"></div>
        {/each}
      </div>
    {:else if $audit.isError}
      <Card>
        <CardContent class="space-y-3 py-6">
          <p class="text-muted text-sm">
            Could not load audit log: {$audit.error?.message ?? 'unknown error'}.
          </p>
          <Button size="sm" onclick={() => void $audit.refetch()}>Reload</Button>
        </CardContent>
      </Card>
    {:else if events.length === 0}
      <Card>
        <CardContent class="flex flex-col items-center gap-3 py-12 text-center">
          <ListTree class="text-muted size-8" aria-hidden="true" />
          <p class="text-muted text-sm">No events match these filters.</p>
        </CardContent>
      </Card>
    {:else}
      <ol class="list-none">
        {#each events as ev (ev.id)}
          <AuditEvent event={ev} />
        {/each}
      </ol>
      {#if $audit.hasNextPage}
        <div class="flex justify-center pt-2">
          <Button
            variant="outline"
            size="sm"
            onclick={() => void $audit.fetchNextPage()}
            disabled={$audit.isFetchingNextPage}
          >
            {#if $audit.isFetchingNextPage}
              <Loader2 class="size-4 animate-spin" aria-hidden="true" />
              Loading…
            {:else}
              Load more
            {/if}
          </Button>
        </div>
      {/if}
    {/if}
  </section>
</PullToRefresh>
