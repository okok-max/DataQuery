import type { ComponentRenderer, RichComponent } from './rich-component-system';
import { buildResultCsv, formatQueryDuration } from './query-result-utils';

const escapeHtml = (value: unknown): string => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[char]!));

/** A query's executed SQL, measurements and rows share one result panel. */
export class DataFrameComponentRenderer implements ComponentRenderer {
  render(component: RichComponent): HTMLElement {
    const panel = document.createElement('section');
    panel.className = 'rich-component rich-dataframe';
    panel.dataset.componentId = component.id;
    const options = component.data;
    const rows: Record<string, unknown>[] = Array.isArray(options.data) ? options.data : [];
    const columns: string[] = Array.isArray(options.columns) ? options.columns.map(String) : [];
    const sql = String(options.executed_sql || '');
    const queryPanel = Boolean(sql);
    if (queryPanel) panel.classList.add('query-result-panel');
    const rowCount = options.row_count ?? rows.length;
    const paginated = options.paginated !== false;
    const requestedSize = Number(paginated ? options.page_size ?? 25 : options.max_rows_displayed ?? 100);
    const pageSize = Number.isFinite(requestedSize) && requestedSize > 0 ? Math.floor(requestedSize) || 1 : 25;
    const title = options.title || (queryPanel ? '查询结果' : 'Results');
    panel.setAttribute('aria-label', title);
    panel.innerHTML = `
      <header class="dataframe-header">
        <div class="query-result-heading">
          <div><span class="query-result-eyebrow">${queryPanel ? 'QUERY RESULT' : 'DATA TABLE'}</span>
            <h3 class="dataframe-title">${escapeHtml(title)}</h3></div>
          ${queryPanel ? '<span class="query-result-success">✓ 执行成功</span>' : ''}
        </div>
        ${options.description ? `<p class="dataframe-description">${escapeHtml(options.description)}</p>` : ''}
        <div class="dataframe-meta">
          <span><strong>${escapeHtml(rowCount)}</strong> 行</span>
          <span><strong>${columns.length}</strong> 列</span>
          ${queryPanel ? `<span title="数据库执行及获取结果的耗时，不含模型生成时间">查询耗时 <strong>${formatQueryDuration(options.execution_time_ms)}</strong></span>` : ''}
        </div>
      </header>
      ${queryPanel ? `
        <div class="query-result-sql">
          <div class="query-result-sql-heading"><span>已执行 SQL</span>
            <button type="button" class="export-btn copy-sql-btn">复制 SQL</button></div>
          <details open><summary>SQL 语句</summary><pre tabindex="0"><code>${escapeHtml(sql)}</code></pre></details>
        </div>` : ''}
      <div class="dataframe-actions">
        ${options.searchable !== false ? '<div class="dataframe-search"><input type="search" placeholder="搜索结果…" aria-label="搜索查询结果" class="search-input"></div>' : '<span>结果表格</span>'}
        ${options.exportable !== false ? '<button type="button" class="export-btn download-results-btn">下载 CSV</button>' : ''}
      </div>
      <div class="query-result-feedback" role="status" aria-live="polite"></div>
      <div class="dataframe-table-container" tabindex="0" aria-label="查询结果表格">
        <table class="dataframe-table ${options.striped !== false ? 'striped' : ''} ${options.bordered !== false ? 'bordered' : ''} ${options.compact ? 'compact' : ''}">
          <thead><tr>${columns.map((column, index) => `<th scope="col" data-column-index="${index}">${
            options.sortable !== false ? `<button type="button" class="query-sort-btn">${escapeHtml(column)}<span class="sort-indicator" aria-hidden="true"></span></button>` : escapeHtml(column)
          }</th>`).join('')}</tr></thead><tbody></tbody>
        </table>
        <div class="dataframe-empty" hidden>没有匹配的结果</div>
      </div>
      <footer class="query-result-footer">
        <span class="query-result-range" aria-live="polite"></span>
        ${paginated ? '<div class="query-result-pagination"><button type="button" class="export-btn previous-page" aria-label="上一页">上一页</button><span class="query-result-page"></span><button type="button" class="export-btn next-page" aria-label="下一页">下一页</button></div>' : ''}
      </footer>`;

    let page = 0;
    let search = '';
    let sortColumn: string | undefined;
    let ascending = true;
    let filteredRows = rows;
    const feedback = panel.querySelector('.query-result-feedback') as HTMLElement;
    const refresh = (): void => {
      filteredRows = search ? rows.filter(row => columns.some(column => String(row[column] ?? '').toLowerCase().includes(search))) : [...rows];
      if (sortColumn !== undefined) {
        const column = sortColumn;
        filteredRows.sort((left, right) => {
          const a = left[column], b = right[column];
          if (a == null && b == null) return 0;
          if (a == null) return 1;
          if (b == null) return -1;
          const comparison = typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), undefined, { numeric: true });
          return ascending ? comparison : -comparison;
        });
      }
      const pages = Math.max(1, Math.ceil(filteredRows.length / pageSize));
      page = Math.min(page, pages - 1);
      const start = paginated ? page * pageSize : 0;
      const shown = filteredRows.slice(start, start + pageSize);
      const tbody = panel.querySelector('tbody')!;
      tbody.innerHTML = shown.map(row => `<tr>${columns.map(column => {
        const kind = options.column_types?.[column];
        const cellClass = ['number', 'date', 'boolean'].includes(kind) ? `cell-${kind}` : '';
        const value = row[column];
        const formatted = value == null ? '<em class="null-value">NULL</em>' : escapeHtml(
          kind === 'number' && typeof value === 'number' ? value.toLocaleString() : String(value)
        );
        return `<td class="${cellClass}">${formatted}</td>`;
      }).join('')}</tr>`).join('');
      (panel.querySelector('.dataframe-empty') as HTMLElement).hidden = shown.length > 0;
      panel.querySelector('.query-result-range')!.textContent = filteredRows.length
        ? `显示 ${start + 1}–${start + shown.length} / ${filteredRows.length} 行${search ? `（共 ${rowCount} 行）` : ''}`
        : `0 行${search ? `（共 ${rowCount} 行）` : ''}`;
      const previous = panel.querySelector('.previous-page') as HTMLButtonElement | null;
      const next = panel.querySelector('.next-page') as HTMLButtonElement | null;
      if (previous && next) {
        previous.disabled = page === 0;
        next.disabled = page >= pages - 1;
        panel.querySelector('.query-result-page')!.textContent = `${page + 1} / ${pages}`;
      }
    };
    panel.querySelector('.search-input')?.addEventListener('input', event => {
      search = (event.target as HTMLInputElement).value.toLowerCase();
      page = 0;
      refresh();
    });
    panel.querySelector('.previous-page')?.addEventListener('click', () => { page--; refresh(); });
    panel.querySelector('.next-page')?.addEventListener('click', () => { page++; refresh(); });
    panel.querySelectorAll<HTMLButtonElement>('.query-sort-btn').forEach(button => button.addEventListener('click', () => {
      const header = button.closest('th')!;
      const column = columns[Number(header.dataset.columnIndex)];
      ascending = sortColumn === column ? !ascending : true;
      sortColumn = column;
      page = 0;
      panel.querySelectorAll('th').forEach(th => {
        th.removeAttribute('aria-sort');
        const indicator = th.querySelector('.sort-indicator');
        if (indicator) indicator.textContent = '';
      });
      header.setAttribute('aria-sort', ascending ? 'ascending' : 'descending');
      button.querySelector('.sort-indicator')!.textContent = ascending ? ' ↑' : ' ↓';
      refresh();
    }));
    panel.querySelector('.copy-sql-btn')?.addEventListener('click', async () => {
      try {
        await this.copySql(sql, panel);
        feedback.textContent = 'SQL 已复制';
      } catch {
        const details = panel.querySelector('details')!;
        details.open = true;
        const code = panel.querySelector('code')!;
        const selection = panel.ownerDocument.getSelection();
        const range = panel.ownerDocument.createRange();
        range.selectNodeContents(code);
        selection?.removeAllRanges();
        selection?.addRange(range);
        feedback.textContent = '自动复制不可用，请选中 SQL 后按 Ctrl+C（Mac 使用 ⌘C）';
      }
    });
    panel.querySelector('.download-results-btn')?.addEventListener('click', () => {
      const filename = String(options.output_file || 'query_results.csv').split(/[\\/]/).pop() || 'query_results.csv';
      const blob = new Blob([buildResultCsv(rows, columns)], { type: 'text/csv;charset=utf-8;' });
      const url = URL.createObjectURL(blob);
      const link = panel.ownerDocument.createElement('a');
      link.href = url;
      link.download = filename;
      panel.ownerDocument.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      feedback.textContent = `已导出全部 ${rows.length} 行（CSV）`;
    });
    refresh();
    return panel;
  }

  private async copySql(sql: string, panel: HTMLElement): Promise<void> {
    if (navigator.clipboard?.writeText) {
      try { await navigator.clipboard.writeText(sql); return; } catch { /* Try the HTTP-compatible fallback. */ }
    }
    const doc = panel.ownerDocument;
    const input = doc.createElement('textarea');
    input.value = sql;
    input.style.cssText = 'position:fixed;left:-10000px;top:0;';
    // Keep focus within the chat's shadow root when present.
    const root = panel.getRootNode();
    (root instanceof ShadowRoot ? root : doc.body).appendChild(input);
    const focused = root instanceof ShadowRoot ? root.activeElement : doc.activeElement;
    try {
      input.focus();
      input.select();
      if (!doc.execCommand('copy')) throw new Error('Copy unavailable');
    } finally {
      input.remove();
      if (focused instanceof HTMLElement) focused.focus();
    }
  }

  update(element: HTMLElement, component: RichComponent): void {
    element.replaceWith(this.render(component));
  }

  remove(element: HTMLElement): void { element.remove(); }
}
