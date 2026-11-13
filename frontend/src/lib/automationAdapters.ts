export type AutomationAssetKind = 'api' | 'ui' | 'load';

export interface AutomationAdapter {
  assetKind: AutomationAssetKind;
  sourceTypes: readonly string[];
  validator: 'pytest-static' | 'playwright-project' | 'load-tool-specific';
  executor: 'pytest-sandbox' | 'playwright-sandbox' | 'load-dedicated';
  resultModel: 'junit-api' | 'playwright-artifacts' | 'load-timeseries';
  enabled: boolean;
}

export const automationAdapters: Record<AutomationAssetKind, AutomationAdapter> = {
  api: {
    assetKind: 'api',
    sourceTypes: ['openapi', 'postman', 'pytest_project'],
    validator: 'pytest-static',
    executor: 'pytest-sandbox',
    resultModel: 'junit-api',
    enabled: true,
  },
  ui: {
    assetKind: 'ui',
    sourceTypes: ['ai_scenario', 'playwright_spec', 'playwright_project'],
    validator: 'playwright-project',
    executor: 'playwright-sandbox',
    resultModel: 'playwright-artifacts',
    enabled: true,
  },
  load: {
    assetKind: 'load',
    sourceTypes: ['k6_script', 'locust_project', 'jmeter_plan'],
    validator: 'load-tool-specific',
    executor: 'load-dedicated',
    resultModel: 'load-timeseries',
    enabled: false,
  },
};
