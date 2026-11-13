export function partitionScenarioCases<T extends { scenario_revision: number }>(items: T[], revision: number) {
  return {
    current: items.filter((item) => item.scenario_revision === revision),
    historical: items.filter((item) => item.scenario_revision !== revision),
  };
}

export function behaviorChanged(
  original: { url: string; scenario_description: string },
  update: { url?: string; scenario_description?: string; [key: string]: unknown },
) {
  return (update.url !== undefined && update.url !== original.url)
    || (update.scenario_description !== undefined && update.scenario_description !== original.scenario_description);
}
