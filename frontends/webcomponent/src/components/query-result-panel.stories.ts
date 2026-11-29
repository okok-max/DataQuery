import type { Meta, StoryObj } from '@storybook/web-components';
import { ComponentManager } from './rich-component-system';
import { vannaDesignTokens } from '../styles/vanna-design-tokens';

export default { title: 'Rich Components/Query Result Panel', parameters: { layout: 'padded' } } satisfies Meta;
type Story = StoryObj;

function preview(empty = false): HTMLElement {
  const host = document.createElement('div');
  host.style.cssText = 'max-width:960px;margin:auto;padding:24px;background:#f6f3fa';
  const root = host.attachShadow({ mode: 'open' });
  const style = document.createElement('style');
  style.textContent = vannaDesignTokens.cssText;
  root.append(style);
  const container = document.createElement('div');
  root.append(container);
  const manager = new ComponentManager(container);
  manager.processUpdate({ operation: 'create', target_id: 'query-preview', timestamp: new Date().toISOString(), component: {
    id: 'query-preview', type: 'dataframe', lifecycle: 'create', children: [],
    timestamp: new Date().toISOString(), visible: true, interactive: false,
    data: {
      title: '查询结果', columns: ['员工编号', '姓名', '销售额'], row_count: empty ? 0 : 125,
      data: empty ? [] : Array.from({ length: 125 }, (_, index) => ({ 员工编号: index + 1, 姓名: `员工 ${index + 1}`, 销售额: (index + 1) * 1250 })),
      executed_sql: 'SELECT employee_id, first_name, sales_ytd\nFROM sales.salesperson\nORDER BY sales_ytd DESC;',
      execution_time_ms: 128.4, output_file: 'query_results_preview.csv',
      column_types: { 销售额: 'number' },
    },
  } });
  return host;
}

export const QueryResult: Story = { render: () => preview() };
export const EmptyQueryResult: Story = { render: () => preview(true) };
