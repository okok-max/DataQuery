// Log build information when the module loads
console.log(
  '%c🎨 DataQuery Web Components',
  'color: #4CAF50; font-weight: bold; font-size: 14px;'
);
console.log(
  `%c📦 Version: ${__BUILD_VERSION__}`,
  'color: #2196F3; font-weight: bold;'
);
console.log(
  `%c🕐 Built: ${__BUILD_TIME__}`,
  'color: #FF9800; font-weight: bold;'
);
console.log(
  '%c━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━',
  'color: #9E9E9E;'
);

export { DataQueryChat } from './components/dataquery-chat';
export { DataQueryMessage } from './components/dataquery-message';
export { DataQueryStatusBar } from './components/dataquery-status-bar';
export { DataQueryProgressTracker } from './components/dataquery-progress-tracker';
// Legacy Vanna-compatible exports
export { DataQueryMessage as VannaMessage } from './components/dataquery-message';
export { DataQueryStatusBar as VannaStatusBar } from './components/dataquery-status-bar';
export { DataQueryProgressTracker as VannaProgressTracker } from './components/dataquery-progress-tracker';
export { PlotlyChart } from './components/plotly-chart';
export { SchemaManagementPage } from './components/schema-management-page';

// Rich component system
export {
  ComponentRegistry,
  ComponentManager,
  CardComponentRenderer,
  TaskListComponentRenderer,
  ProgressBarComponentRenderer,
  NotificationComponentRenderer,
  StatusIndicatorComponentRenderer,
  TextComponentRenderer
} from './components/rich-component-system';

// Rich component styles are injected automatically by the ComponentManager
