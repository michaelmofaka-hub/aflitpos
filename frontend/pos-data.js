import {
    apiRequest,
    connectRealtime,
    HttpError,
    saveMutation,
    syncQueuedMutations,
} from './data-api.js';
import {
    createClientId,
    getCached,
    queuedMutations,
    setCached,
    updateQueuedMutation,
} from './offline-store.js';

let userId = 0;
let stocks = [];
let sales = [];
let transactions = [];
let settings = {};
let pendingSale;
let transactionKind = 'all';
let selectedTransaction;
let stopRealtime;

const byId = id => document.getElementById(id);
const money = amount => `KSh ${Number(amount || 0).toFixed(2)}`;
const stockForm = byId('addstockform');
const stockMessage = byId('stock-message');
const stockListMessage = byId('stock-list-message');
const transactionMessage = byId('transaction-message');

function setSyncMessage(message) {
    const status = byId('sync-status');
    if (status) status.textContent = message;
}

function displayError(element, error) {
    if (element) {
        element.textContent = error instanceof Error ? error.message : 'Request failed.';
    }
}

function dateKey(value) {
    return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(value.getDate()).padStart(2, '0')}`;
}

function currentUserId() {
    const value = Number(sessionStorage.getItem('pos_user_id'));
    return Number.isInteger(value) && value > 0 ? value : 0;
}

function applyShopProfile() {
    const name = settings.shop_name || 'aflit POS';
    document.querySelector('.logo').textContent = name;
    document.title = name;
    byId('settings-shop-name').value = settings.shop_name || '';
    byId('settings-shop-location').value = settings.location || '';
    byId('settings-shop-phone').value = settings.phone || '';
    byId('settings-shop-email').value = settings.email || '';
    byId('default-report-group').value = settings.report_group || 'day';
    byId('report-group').value = settings.report_group || 'day';
}

function updateProductOptions() {
    const datalist = byId('fromstore');
    const purchaseSelect = byId('purchase-stock');
    datalist.replaceChildren();
    purchaseSelect.replaceChildren();

    stocks.forEach(stock => {
        const option = document.createElement('option');
        option.value = stock.name;
        option.dataset.stockId = stock.stock_id;
        datalist.appendChild(option);

        const purchaseOption = document.createElement('option');
        purchaseOption.value = stock.stock_id;
        purchaseOption.textContent = `${stock.name} (${Number(stock.value).toFixed(3)} kg)`;
        purchaseSelect.appendChild(purchaseOption);
    });
}

async function loadStockMovements() {
    const message = byId('stock-history-message');
    const rows = byId('stock-history-rows');
    if (!userId || !sessionStorage.getItem('pos_access_token')) {
        message.textContent = 'Sign in to view stock movement history.';
        rows.replaceChildren();
        return;
    }

    message.textContent = 'Loading stock movement history…';
    try {
        const movements = await apiRequest('/api/stocks/movements?limit=500');
        rows.replaceChildren();
        if (!movements.length) {
            message.textContent = 'No stock movements have been recorded yet.';
            return;
        }

        movements.forEach(movement => {
            const row = document.createElement('tr');
            const values = [
                movement.created_at ? new Date(movement.created_at.replace(' ', 'T') + 'Z').toLocaleString() : '—',
                movement.stock_name || `Stock #${movement.stock_id}`,
                String(movement.movement_type || '').replaceAll('_', ' '),
                `${movement.quantity_delta > 0 ? '+' : ''}${Number(movement.quantity_delta).toFixed(3)}`,
                Number(movement.quantity_before).toFixed(3),
                Number(movement.quantity_after).toFixed(3),
                movement.reference_id
                    ? `${movement.reference_type} #${movement.reference_id}`
                    : movement.reference_type || '—',
            ];
            values.forEach(value => {
                const cell = document.createElement('td');
                cell.textContent = String(value);
                row.appendChild(cell);
            });
            rows.appendChild(row);
        });
        message.textContent = `Showing the latest ${movements.length} stock movement(s).`;
    } catch (error) {
        displayError(message, error);
    }
}

function renderStocks() {
    const list = byId('stock-list');
    list.replaceChildren();
    stocks.forEach(stock => {
        const item = document.createElement('article');
        item.className = 'item';

        const details = document.createElement('div');
        details.className = 'itemrow1';
        const name = document.createElement('p');
        name.className = 'name';
        name.textContent = stock.name;
        const quantity = document.createElement('span');
        quantity.className = 'amount';
        quantity.textContent = `${Number(stock.value).toFixed(3)} kg`;
        details.append(name, quantity);

        const price = document.createElement('span');
        price.textContent = money(stock.price);
        item.append(details, price);

        if (!stock.local_id) {
            const actions = document.createElement('div');
            actions.className = 'itemcolumn';
            const edit = document.createElement('button');
            edit.type = 'button';
            edit.textContent = 'edit';
            edit.addEventListener('click', () => {
                stockForm.dataset.stockId = String(stock.stock_id);
                byId('stock-name').value = stock.name;
                byId('stock-value').value = String(stock.value);
                byId('stock-price').value = String(stock.price);
                stockMessage.textContent = '';
                document.querySelector('.addstocksection').style.display = 'flex';
            });
            const remove = document.createElement('button');
            remove.type = 'button';
            remove.textContent = 'delete';
            remove.addEventListener('click', () => deleteStock(stock));
            actions.append(edit, remove);
            item.appendChild(actions);
        }
        list.appendChild(item);
    });

    byId('stock-products-count').textContent = String(stocks.length);
    const quantity = stocks.reduce((sum, stock) => sum + Number(stock.value), 0);
    byId('stock-quantity-total').textContent = quantity.toFixed(3);
    stockListMessage.textContent = stocks.length
        ? `${stocks.length} stock item(s).`
        : 'No stock has been added yet.';
    updateProductOptions();
    renderProductCards();
    renderDashboard();
    renderNotifications();
}

function renderProductCards() {
    const list = document.querySelector('.product-list');
    list.replaceChildren();
    const query = byId('product-search').value.trim().toLowerCase();
    stocks
        .filter(stock => stock.name.toLowerCase().includes(query))
        .forEach(stock => {
            const card = document.createElement('article');
            card.className = 'product-item';
            const name = document.createElement('h3');
            name.textContent = stock.name;
            const quantity = document.createElement('span');
            quantity.textContent = `${Number(stock.value).toFixed(3)} kg`;
            const price = document.createElement('p');
            price.textContent = `Price: ${money(stock.price)}`;
            card.append(name, quantity, price);
            list.appendChild(card);
        });
}

function renderDashboard(summary) {
    const total = summary?.sales_total
        ?? sales.reduce((sum, sale) => sum + Number(sale.total), 0);
    const count = summary?.sales_count ?? sales.length;
    byId('overview-sales-total').textContent = money(total);
    byId('overview-sales-count').textContent = String(count);
    byId('overview-products-count').textContent = String(stocks.length);
    byId('overview-stock-quantity').textContent = stocks
        .reduce((sum, stock) => sum + Number(stock.value), 0)
        .toFixed(3);

    const recent = byId('overview-recent-sales');
    recent.replaceChildren();
    sales.slice(0, 5).forEach(sale => {
        const row = document.createElement('tr');
        [
            `#${sale.sale_id || sale.client_id}`,
            money(sale.total),
            sale.payment_method || 'Cash (pending sync)',
            String(sale.created_at || '').slice(0, 10),
        ].forEach(value => {
            const cell = document.createElement('td');
            cell.textContent = value;
            row.appendChild(cell);
        });
        recent.appendChild(row);
    });
    renderNotifications();
}

function renderNotifications() {
    const list = byId('notification-list');
    const total = byId('notification-alert-total');
    const summary = byId('notification-summary-message');
    const badge = byId('notification-count');
    if (!list || !total || !summary || !badge) return;

    const unavailable = stocks.filter(stock => Number(stock.value) <= 0);
    total.textContent = String(unavailable.length);
    summary.textContent = unavailable.length
        ? `${unavailable.length} item(s) are currently out of stock.`
        : userId ? 'No out-of-stock items at the moment.' : 'Sign in to view your business notifications.';
    badge.textContent = String(unavailable.length);
    badge.hidden = unavailable.length === 0;

    list.replaceChildren();
    if (!userId) {
        const empty = document.createElement('p');
        empty.className = 'notification-empty';
        empty.textContent = 'Sign in to load notifications.';
        list.appendChild(empty);
        return;
    }

    unavailable.forEach(stock => {
        const card = document.createElement('article');
        card.className = 'notification-entry notification-alert';
        const heading = document.createElement('h3');
        heading.textContent = 'Stock unavailable';
        const message = document.createElement('p');
        message.textContent = `${stock.name} has reached zero quantity. Restock it before accepting another sale.`;
        const meta = document.createElement('span');
        meta.textContent = 'Inventory alert';
        card.append(heading, message, meta);
        list.appendChild(card);
    });

    sales.slice(0, 8).forEach(sale => {
        const card = document.createElement('article');
        card.className = 'notification-entry notification-activity';
        const heading = document.createElement('h3');
        heading.textContent = 'Sale recorded';
        const message = document.createElement('p');
        message.textContent = `Sale #${sale.sale_id || sale.client_id || 'local'} · ${money(sale.total)}`;
        const meta = document.createElement('span');
        meta.textContent = sale.created_at ? new Date(sale.created_at).toLocaleString() : 'Recent activity';
        card.append(heading, message, meta);
        list.appendChild(card);
    });

    if (!list.children.length) {
        const empty = document.createElement('p');
        empty.className = 'notification-empty';
        empty.textContent = 'You are all caught up. New stock alerts and sales activity will appear here.';
        list.appendChild(empty);
    }
}

function renderTransactions() {
    const rows = byId('transaction-rows');
    rows.replaceChildren();
    const query = byId('transaction-search').value.trim().toLowerCase();
    const selectedDate = byId('transaction-date').value;
    const visible = transactions.filter(transaction => {
        if (transactionKind !== 'all' && transaction.type !== transactionKind) return false;
        if (selectedDate && !String(transaction.created_at).startsWith(selectedDate)) return false;
        return !query || JSON.stringify(transaction).toLowerCase().includes(query);
    });

    byId('transaction-count').textContent = `${visible.length} records`;
    transactionMessage.textContent = visible.length ? '' : 'No transactions match these filters.';
    visible.forEach(transaction => {
        const row = document.createElement('div');
        row.className = 'transaction';
        [
            transaction.id,
            transaction.type,
            transaction.status,
            transaction.method,
        ].forEach((value, index) => {
            const detail = document.createElement('span');
            detail.textContent = value;
            if (index > 0) detail.className = 'type';
            row.appendChild(detail);
        });
        const amount = document.createElement('p');
        amount.textContent = money(transaction.amount);
        row.appendChild(amount);
        row.addEventListener('click', () => showTransaction(transaction));
        rows.appendChild(row);
    });
}

function showTransaction(transaction) {
    selectedTransaction = transaction;
    byId('transaction-detail-status').textContent = transaction.status;
    byId('transaction-detail-total').textContent = money(transaction.amount);
    byId('transaction-detail-paid').textContent = money(transaction.paid);
}

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, character => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
    })[character]);
}

function printSelectedTransaction() {
    if (!selectedTransaction) {
        transactionMessage.textContent = 'Select a transaction before printing.';
        return;
    }
    const printWindow = window.open('', '_blank', 'width=520,height=720');
    if (!printWindow) {
        transactionMessage.textContent = 'Allow pop-ups to print this receipt.';
        return;
    }
    const items = Array.isArray(selectedTransaction.items) ? selectedTransaction.items : [];
    const rows = items.map(item => {
        const stock = stocks.find(entry => String(entry.stock_id) === String(item.stock_id));
        const name = item.name || stock?.name || 'Stock item';
        const quantity = Number(item.quantity || 0);
        const unitPrice = Number(item.unit_price ?? item.unit_cost ?? 0);
        const total = Number(item.total || 0);
        return '<tr>' +
            '<td>' + escapeHtml(name) + '</td>' +
            '<td>' + quantity.toFixed(3) + '</td>' +
            '<td>' + money(unitPrice) + '</td>' +
            '<td>' + money(total) + '</td>' +
            '</tr>';
    }).join('');
    printWindow.document.open();
    printWindow.document.write(
        '<!doctype html><html><head><meta charset="utf-8"><title>POS receipt</title>' +
        '<style>body{font:14px Arial,sans-serif;padding:24px;color:#111}h1{text-align:center}' +
        'table{width:100%;border-collapse:collapse;margin-top:20px}th,td{padding:8px 4px;' +
        'border-bottom:1px solid #ddd;text-align:left}.total{font-weight:bold;text-align:right;' +
        'margin-top:20px}</style></head><body>' +
        '<h1>Receipt</h1><p>Reference: ' + escapeHtml(selectedTransaction.id) + '</p>' +
        '<p>Date: ' + escapeHtml(selectedTransaction.created_at) + '</p>' +
        '<p>Type: ' + escapeHtml(selectedTransaction.type) + '</p>' +
        '<table><thead><tr><th>Item</th><th>Qty</th><th>Unit price/cost</th><th>Total</th>' +
        '</tr></thead><tbody>' + rows + '</tbody></table>' +
        '<p class="total">Total: ' + escapeHtml(money(selectedTransaction.amount)) + '</p>' +
        '<p>Paid/recorded: ' + escapeHtml(money(selectedTransaction.paid)) + '</p>' +
        '<p>Payment: ' + escapeHtml(selectedTransaction.method || '—') + '</p>' +
        '</body></html>'
    );
    printWindow.document.close();
    printWindow.focus();
    printWindow.print();
}

function renderReport(report) {
    const summary = report.summary;
    byId('report-revenue').textContent = money(summary.revenue);
    byId('report-transactions').textContent = String(summary.transactions);
    byId('report-average').textContent = money(summary.average_sale);
    byId('report-units').textContent = Number(summary.units_sold).toFixed(3);
    renderTable(byId('report-trend'), report.trend.map(period => [
        period.label,
        money(period.revenue),
        String(period.sales),
    ]));
    renderTable(byId('report-payments'), report.payment_methods.map(payment => [
        payment.method,
        String(payment.transactions),
        money(payment.revenue),
    ]));
    renderTable(byId('report-products'), report.products.map(product => [
        product.name,
        Number(product.units).toFixed(3),
        money(product.revenue),
    ]));
    byId('report-message').textContent = `${summary.transactions} completed sale(s).`;
}

function renderTable(table, rows) {
    table.replaceChildren();
    if (!rows.length) {
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 3;
        cell.textContent = 'No data for this period.';
        row.appendChild(cell);
        table.appendChild(row);
        return;
    }
    rows.forEach(values => {
        const row = document.createElement('tr');
        values.forEach(value => {
            const cell = document.createElement('td');
            cell.textContent = String(value);
            row.appendChild(cell);
        });
        table.appendChild(row);
    });
}

function reconcileStocks(serverStocks, pending) {
    const result = [...serverStocks];
    for (const mutation of pending) {
        if (mutation.type === 'stock-create' && mutation.localRecord) {
            if (!result.some(stock => stock.local_id === mutation.localId)) {
                result.push(mutation.localRecord);
            }
        } else if (mutation.type === 'stock-update' && mutation.localRecord) {
            const index = result.findIndex(stock =>
                String(stock.stock_id) === String(mutation.localRecord.stock_id)
            );
            if (index >= 0) result[index] = mutation.localRecord;
        } else if (mutation.type === 'stock-delete') {
            const id = mutation.body.stock_id;
            const index = result.findIndex(stock => String(stock.stock_id) === String(id));
            if (index >= 0) result.splice(index, 1);
        } else if (mutation.type === 'sale') {
            mutation.body.items.forEach(line => {
                const stock = result.find(item => String(item.stock_id) === String(line.stock_id));
                if (stock) stock.value = Number(stock.value) - Number(line.quantity);
            });
        } else if (mutation.type === 'purchase') {
            const stock = result.find(item =>
                String(item.stock_id) === String(mutation.body.stock_id)
            );
            if (stock) stock.value = Number(stock.value) + Number(mutation.body.quantity);
        }
    }
    return result;
}

function pendingRecords(pending, type) {
    return pending
        .filter(mutation => mutation.type === type && mutation.localRecord)
        .map(mutation => mutation.localRecord);
}

async function loadResource(resource, path, apply, merge) {
    const pending = await queuedMutations(userId);
    try {
        const data = await apiRequest(path);
        const merged = merge ? merge(data, pending) : data;
        await setCached(userId, resource, merged);
        apply(merged);
    } catch (error) {
        if (error instanceof HttpError && error.status < 500) {
            setSyncMessage(`${resource}: ${error.message}`);
            return;
        }
        const cached = await getCached(userId, resource);
        if (cached !== undefined) {
            apply(cached);
            setSyncMessage(`Offline — showing saved ${resource}.`);
        } else {
            setSyncMessage(`${resource}: ${error instanceof Error ? error.message : 'Unable to load.'}`);
        }
    }
}

function mergeSales(serverSales, pending) {
    const syncedIds = new Set(serverSales.map(sale => sale.client_id));
    return [
        ...pendingRecords(pending, 'sale').filter(sale => !syncedIds.has(sale.client_id)),
        ...serverSales,
    ];
}

function mergeTransactions(serverTransactions, pending) {
    const syncedIds = new Set(serverTransactions.map(item => item.client_id).filter(Boolean));
    return [
        ...pending
            .filter(mutation => ['sale', 'purchase'].includes(mutation.type))
            .map(mutation => mutation.localRecord)
            .filter(record => record && !syncedIds.has(record.client_id)),
        ...serverTransactions,
    ];
}

async function loadStocks() {
    await loadResource('stocks', '/api/stocks', data => {
        stocks = data;
        renderStocks();
    }, reconcileStocks);
}

async function loadSales() {
    await loadResource('sales', '/api/sales', data => {
        sales = data;
        renderDashboard();
    }, mergeSales);
}

async function loadTransactions() {
    await loadResource('transactions', '/api/transactions', data => {
        transactions = data;
        renderTransactions();
    }, mergeTransactions);
}

async function loadSettings() {
    await loadResource('settings', '/api/settings', data => {
        settings = data;
        applyShopProfile();
    }, (serverSettings, pending) => {
        const mutation = [...pending].reverse().find(item => item.type === 'settings');
        return mutation?.localRecord || serverSettings;
    });
}

async function loadDashboard() {
    await loadResource('dashboard', '/api/dashboard', renderDashboard);
}

function reportPath() {
    const parameters = new URLSearchParams();
    const start = byId('report-start').value;
    const end = byId('report-end').value;
    if (start) parameters.set('start_date', start);
    if (end) parameters.set('end_date', end);
    parameters.set('grouping', byId('report-group').value);
    return `/api/reports?${parameters}`;
}

function localReport() {
    const start = byId('report-start').value;
    const end = byId('report-end').value;
    const group = byId('report-group').value;
    const filtered = sales.filter(sale => {
        const day = String(sale.created_at || '').slice(0, 10);
        return (!start || day >= start) && (!end || day <= end);
    });
    const buckets = new Map();
    const payments = new Map();
    const products = new Map();
    filtered.forEach(sale => {
        const day = String(sale.created_at).slice(0, 10);
        const date = new Date(`${day}T00:00:00`);
        const key = group === 'month'
            ? day.slice(0, 7)
            : group === 'week'
                ? dateKey(new Date(date.setDate(date.getDate() - ((date.getDay() + 6) % 7))))
                : day;
        const bucket = buckets.get(key) || { label: group === 'week' ? `Week of ${key}` : key, revenue: 0, sales: 0 };
        bucket.revenue += Number(sale.total);
        bucket.sales += 1;
        buckets.set(key, bucket);
        const method = sale.payment_method || 'Cash (pending sync)';
        const payment = payments.get(method) || { method, transactions: 0, revenue: 0 };
        payment.transactions += 1;
        payment.revenue += Number(sale.total);
        payments.set(method, payment);
        (sale.items || []).forEach(item => {
            const product = products.get(item.name) || { name: item.name, units: 0, revenue: 0 };
            product.units += Number(item.quantity);
            product.revenue += Number(item.total);
            products.set(item.name, product);
        });
    });
    const revenue = filtered.reduce((sum, sale) => sum + Number(sale.total), 0);
    return {
        summary: {
            revenue,
            transactions: filtered.length,
            average_sale: filtered.length ? revenue / filtered.length : 0,
            units_sold: filtered.reduce(
                (sum, sale) => sum + (sale.items || []).reduce(
                    (itemSum, item) => itemSum + Number(item.quantity),
                    0
                ),
                0
            ),
        },
        trend: [...buckets.values()].sort((a, b) => a.label.localeCompare(b.label)),
        payment_methods: [...payments.values()],
        products: [...products.values()],
    };
}

async function loadReport() {
    try {
        const report = await apiRequest(reportPath());
        await setCached(userId, 'report', report);
        renderReport(report);
    } catch (error) {
        renderReport(localReport());
        byId('report-message').textContent = error instanceof Error
            ? `Showing saved report data. ${error.message}`
            : 'Showing saved report data.';
    }
}

async function refreshAll() {
    if (!sessionStorage.getItem('pos_access_token') || !userId) return;
    const tasks = [
        loadStocks(),
        loadSales(),
        loadTransactions(),
        loadSettings(),
        loadDashboard(),
        loadReport(),
    ];
    if (!byId('stock-history').hidden) tasks.push(loadStockMovements());
    await Promise.all(tasks);
}

async function syncPending() {
    if (!navigator.onLine || !userId || !sessionStorage.getItem('pos_access_token')) return;
    const result = await syncQueuedMutations(userId);
    const status = result.remaining
        ? `${result.remaining} change(s) waiting to sync${result.error ? `: ${result.error}` : ''}`
        : 'Online — all changes synced.';
    setSyncMessage(status);
    if (result.synced) await refreshAll();
}

async function beginSession() {
    userId = currentUserId();
    if (!userId || !sessionStorage.getItem('pos_access_token')) {
        setSyncMessage('Sign in to load business data.');
        return;
    }

    if (stopRealtime) stopRealtime();
    stopRealtime = connectRealtime(() => {
        refreshAll().catch(error => setSyncMessage(error.message));
    }, (connected, error) => {
        if (error) setSyncMessage(`Live updates unavailable: ${error}`);
        else setSyncMessage(connected ? 'Online — live updates connected.' : 'Offline — changes will queue.');
    });

    await refreshAll();
    await syncPending();
}

async function saveStock(event) {
    event.preventDefault();
    if (!userId) return displayError(stockMessage, new Error('Sign in before saving stock.'));

    const stockId = stockForm.dataset.stockId;
    const body = {
        name: byId('stock-name').value.trim(),
        value: Number(byId('stock-value').value),
        price: Number(byId('stock-price').value),
    };
    const localId = `local-${createClientId()}`;
    const mutation = stockId
        ? {
            type: 'stock-update',
            path: `/api/stocks/${encodeURIComponent(stockId)}`,
            method: 'PUT',
            body,
        }
        : {
            type: 'stock-create',
            path: '/api/stocks',
            method: 'POST',
            body: { ...body, client_id: createClientId() },
            localId,
        };
    try {
        const result = await saveMutation(userId, mutation);
        const saved = result.queued
            ? { ...body, stock_id: stockId || localId, local_id: stockId ? undefined : localId }
            : result.data;
        stocks = stockId
            ? stocks.map(item => String(item.stock_id) === stockId ? saved : item)
            : [saved, ...stocks];
        if (result.queued && mutation.localId) {
            result.record.localRecord = saved;
            await updateQueuedMutation(result.record);
        } else if (result.queued) {
            result.record.localRecord = saved;
            await updateQueuedMutation(result.record);
        }
        await setCached(userId, 'stocks', stocks);
        renderStocks();
        stockForm.reset();
        delete stockForm.dataset.stockId;
        document.querySelector('.addstocksection').style.display = 'none';
        stockMessage.textContent = result.queued
            ? 'Stock saved on this device; waiting to sync.'
            : 'Stock saved.';
        if (!result.queued) await refreshAll();
    } catch (error) {
        displayError(stockMessage, error);
    }
}

async function deleteStock(stock) {
    if (!confirm(`Delete ${stock.name}?`)) return;
    try {
        const result = await saveMutation(userId, {
            type: 'stock-delete',
            path: `/api/stocks/${encodeURIComponent(stock.stock_id)}`,
            method: 'DELETE',
            body: undefined,
            localRecord: stock,
        });
        stocks = stocks.filter(item => String(item.stock_id) !== String(stock.stock_id));
        if (result.queued) {
            result.record.body = { stock_id: stock.stock_id };
            result.record.localRecord = stock;
            await updateQueuedMutation(result.record);
        }
        await setCached(userId, 'stocks', stocks);
        renderStocks();
        stockMessage.textContent = result.queued
            ? 'Deletion saved on this device; waiting to sync.'
            : 'Stock deleted.';
    } catch (error) {
        displayError(stockMessage, error);
    }
}

function prepareSale(event) {
    event.preventDefault();
    const name = byId('product-name').value.trim();
    const stock = stocks.find(item => item.name === name);
    const quantity = Number(byId('quantity').value);
    const unitPrice = Number(byId('sale-price').value);
    if (!stock) return alert('Choose a product from the current stock list.');
    if (!Number.isFinite(quantity) || quantity <= 0 || quantity > Number(stock.value)) {
        return alert('Enter a quantity available in stock.');
    }
    if (!Number.isFinite(unitPrice) || unitPrice < 0) {
        return alert('Enter a valid sale price per kg.');
    }

    pendingSale = {
        stockId: stock.stock_id,
        name: stock.name,
        quantity,
        unitPrice,
        total: Math.round(quantity * unitPrice * 100) / 100,
    };
    byId('payment-total').textContent = money(pendingSale.total);
    document.querySelector('.newsales').style.display = 'none';
    document.querySelector('.payment').style.display = 'flex';
    document.querySelector('.cashpayout').style.display = 'none';
    document.querySelector('.mpesapayout').style.display = 'none';
    document.querySelector('.statusText').textContent = 'Choose a payment method.';
}

async function completeCashSale() {
    if (!pendingSale) {
        document.querySelector('.statusText').textContent = 'Create a sale before taking payment.';
        return;
    }
    const amountPaid = Number(byId('cash-paid').value);
    if (!Number.isFinite(amountPaid) || amountPaid < pendingSale.total) {
        document.querySelector('.statusText').textContent =
            `Enter at least ${money(pendingSale.total)} in cash.`;
        return;
    }

    const clientId = createClientId();
    const localRecord = {
        client_id: clientId,
        type: 'sale',
        status: 'pending sync',
        payment_method: 'Cash',
        total: pendingSale.total,
        amount_paid: amountPaid,
        created_at: new Date().toISOString(),
        items: [{
            stock_id: pendingSale.stockId,
            name: pendingSale.name,
            quantity: pendingSale.quantity,
            unit_price: pendingSale.unitPrice,
            total: pendingSale.total,
        }],
    };
    try {
        const result = await saveMutation(userId, {
            type: 'sale',
            path: '/api/sales',
            method: 'POST',
            body: {
                client_id: clientId,
                items: [{
                    stock_id: pendingSale.stockId,
                    quantity: pendingSale.quantity,
                    unit_price: pendingSale.unitPrice,
                }],
                amount_paid: amountPaid,
            },
            localRecord,
        });
        if (result.queued) {
            result.record.localRecord = localRecord;
            await updateQueuedMutation(result.record);
            stocks = stocks.map(stock => String(stock.stock_id) === String(pendingSale.stockId)
                ? { ...stock, value: Number(stock.value) - pendingSale.quantity }
                : stock);
            sales = [localRecord, ...sales];
            await setCached(userId, 'stocks', stocks);
            await setCached(userId, 'sales', sales);
            setSyncMessage('Offline — cash sale queued for sync.');
        } else {
            sales = [result.data, ...sales.filter(sale => sale.sale_id !== result.data.sale_id)];
            await refreshAll();
        }
        document.querySelector('.statusText').textContent =
            `Cash payment recorded. Change: ${money(amountPaid - pendingSale.total)}.`;
        document.querySelector('.payment').style.display = 'none';
        byId('cash-paid').value = '';
        pendingSale = undefined;
        renderDashboard();
        renderTransactions();
        await loadReport();
    } catch (error) {
        displayError(transactionMessage, error);
    }
}

function renderPurchaseOptions() {
    updateProductOptions();
}

async function savePurchase(event) {
    event.preventDefault();
    const stockId = byId('purchase-stock').value;
    const stock = stocks.find(item => String(item.stock_id) === stockId);
    const quantity = Number(byId('purchase-quantity').value);
    const unitCost = Number(byId('purchase-unit-cost').value);
    if (!stock) return displayError(byId('purchase-message'), new Error('Choose a stock item.'));
    if (!Number.isFinite(quantity) || quantity <= 0 ||
        !Number.isFinite(unitCost) || unitCost < 0) {
        return displayError(
            byId('purchase-message'),
            new Error('Enter a valid quantity and unit cost.')
        );
    }

    const clientId = createClientId();
    const record = {
        client_id: clientId,
        purchase_id: clientId,
        stock_id: stock.stock_id,
        type: 'purchase',
        status: 'pending sync',
        amount: Math.round(quantity * unitCost * 100) / 100,
        paid: Math.round(quantity * unitCost * 100) / 100,
        method: 'Purchase',
        supplier: byId('purchase-supplier').value.trim(),
        quantity,
        unit_cost: unitCost,
        created_at: new Date().toISOString(),
    };
    try {
        const result = await saveMutation(userId, {
            type: 'purchase',
            path: '/api/purchases',
            method: 'POST',
            body: {
                client_id: clientId,
                stock_id: stock.stock_id,
                supplier: record.supplier,
                quantity,
                unit_cost: unitCost,
            },
            localRecord: record,
        });
        if (result.queued) {
            result.record.localRecord = record;
            await updateQueuedMutation(result.record);
            stocks = stocks.map(item => String(item.stock_id) === String(stock.stock_id)
                ? { ...item, value: Number(item.value) + quantity }
                : item);
            transactions = [record, ...transactions];
            await setCached(userId, 'stocks', stocks);
            await setCached(userId, 'transactions', transactions);
            byId('purchase-message').textContent = 'Purchase saved offline; waiting to sync.';
        } else {
            byId('purchase-message').textContent = 'Purchase saved.';
            await refreshAll();
        }
        byId('purchase-form').reset();
        renderStocks();
        renderTransactions();
    } catch (error) {
        displayError(byId('purchase-message'), error);
    }
}

async function saveSettings(event) {
    event.preventDefault();
    if (!userId) {
        const messageId = event.currentTarget.id === 'report-preferences-form'
            ? 'report-preferences-message'
            : 'shop-profile-message';
        return displayError(byId(messageId), new Error('Sign in before saving settings.'));
    }

    const isReportPreferences = event.currentTarget.id === 'report-preferences-form';
    const localSettings = {
        shop_name: settings.shop_name || '',
        location: settings.location || '',
        phone: settings.phone || '',
        email: settings.email || '',
        report_group: settings.report_group || 'day',
    };

    if (isReportPreferences) {
        localSettings.report_group = byId('default-report-group').value;
    } else {
        localSettings.shop_name = byId('settings-shop-name').value.trim();
        localSettings.location = byId('settings-shop-location').value.trim();
        localSettings.phone = byId('settings-shop-phone').value.trim();
        localSettings.email = byId('settings-shop-email').value.trim();
    }

    const message = byId(isReportPreferences
        ? 'report-preferences-message'
        : 'shop-profile-message');
    message.textContent = '';

    try {
        const result = await saveMutation(userId, {
            type: 'settings',
            path: '/api/settings',
            method: 'PUT',
            body: localSettings,
            localRecord: localSettings,
        });
        settings = result.queued ? localSettings : result.data;
        if (result.queued) {
            result.record.localRecord = localSettings;
            await updateQueuedMutation(result.record);
        }
        await setCached(userId, 'settings', settings);
        applyShopProfile();
        message.textContent = result.queued
            ? 'Settings saved on this device; waiting to sync.'
            : isReportPreferences ? 'Report preferences saved.' : 'Shop profile saved.';
        await loadReport();
    } catch (error) {
        displayError(message, error);
    }
}

function exportReport() {
    const start = byId('report-start').value;
    const end = byId('report-end').value;
    const filteredSales = sales.filter(sale => {
        const saleDate = String(sale.created_at || '').slice(0, 10);
        return (!start || saleDate >= start) && (!end || saleDate <= end);
    });
    if (!filteredSales.length) {
        byId('report-message').textContent = 'There are no sales to export.';
        return;
    }
    const rows = [
        ['Sale', 'Date', 'Product', 'Quantity', 'Unit price', 'Total', 'Payment method'],
        ...filteredSales.flatMap(sale => (sale.items || []).map(item => [
            sale.sale_id || sale.client_id,
            String(sale.created_at).slice(0, 10),
            item.name,
            item.quantity,
            item.unit_price,
            item.total,
            sale.payment_method || 'Cash (pending sync)',
        ])),
    ];
    const csv = rows.map(row => row.map(value =>
        `"${String(value).replace(/"/g, '""')}"`
    ).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'business-report.csv';
    link.click();
    URL.revokeObjectURL(url);
}

function setTransactionKind(kind) {
    transactionKind = kind;
    renderTransactions();
}

function installHandlers() {
    byId('addstock').addEventListener('click', () => {
        stockForm.reset();
        delete stockForm.dataset.stockId;
        stockMessage.textContent = '';
        document.querySelector('.addstocksection').style.display = 'flex';
    });
    stockForm.querySelector('.cancel').addEventListener('click', () => {
        document.querySelector('.addstocksection').style.display = 'none';
    });
    stockForm.addEventListener('submit', saveStock);
    byId('stock-history-toggle').addEventListener('click', () => {
        const panel = byId('stock-history');
        panel.hidden = !panel.hidden;
        byId('stock-history-toggle').setAttribute('aria-expanded', String(!panel.hidden));
        if (!panel.hidden) loadStockMovements();
    });
    byId('sellstock').addEventListener('click', prepareSale);
    document.querySelector('.newsalebtn').addEventListener('click', () => {
        document.querySelector('.newsales').style.display = 'flex';
    });
    byId('cancel').addEventListener('click', () => {
        document.querySelector('.newsales').style.display = 'none';
    });
    byId('choose-cash').addEventListener('click', () => {
        document.querySelector('.cashpayout').style.display = 'flex';
        document.querySelector('.mpesapayout').style.display = 'none';
    });
    byId('choose-mpesa').addEventListener('click', () => {
        document.querySelector('.mpesapayout').style.display = 'none';
        document.querySelector('.cashpayout').style.display = 'none';
        document.querySelector('.statusText').textContent =
            'M-Pesa is not connected yet. No M-Pesa payment can be requested or recorded. Please use Cash.';
    });
    byId('mpesa-send').addEventListener('click', () => {
        document.querySelector('.statusText').textContent =
            'M-Pesa payments are not configured. This button cannot process a payment.';
    });
    byId('cash-confirm').addEventListener('click', completeCashSale);
    byId('toggle-purchase-form').addEventListener('click', () => {
        byId('purchase-form').hidden = !byId('purchase-form').hidden;
        renderPurchaseOptions();
    });
    byId('purchase-form').addEventListener('submit', savePurchase);
    byId('shop-profile-form').addEventListener('submit', saveSettings);
    byId('report-preferences-form').addEventListener('submit', saveSettings);
    byId('report-generate').addEventListener('click', loadReport);
    byId('report-reset').addEventListener('click', () => {
        byId('report-start').value = '';
        byId('report-end').value = '';
        byId('report-group').value = settings.report_group || 'day';
        loadReport();
    });
    byId('reports-export').addEventListener('click', exportReport);
    byId('export').addEventListener('click', exportReport);
    byId('alltransactions').addEventListener('click', () => setTransactionKind('all'));
    byId('all').addEventListener('click', () => setTransactionKind('all'));
    byId('sales-filter').addEventListener('click', () => setTransactionKind('sale'));
    byId('purchases').addEventListener('click', () => setTransactionKind('purchase'));
    byId('transaction-search').addEventListener('input', renderTransactions);
    byId('transaction-date').addEventListener('change', renderTransactions);
    byId('print').addEventListener('click', printSelectedTransaction);
    byId('edit').addEventListener('click', () => {
        transactionMessage.textContent = selectedTransaction
            ? 'Saved transaction records are locked to protect the audit trail. Record a correcting transaction instead.'
            : 'Select a transaction first.';
    });
    byId('product-search').addEventListener('input', renderProductCards);
    document.querySelector('.search-bar input[placeholder="search stock name or barcode"]')
        .addEventListener('input', event => {
            const query = event.target.value.trim().toLowerCase();
            document.querySelectorAll('#stock-list .item').forEach(item => {
                item.hidden = !item.textContent.toLowerCase().includes(query);
            });
        });
    window.addEventListener('online', syncPending);
}

export function initializePosData() {
    installHandlers();
    document.addEventListener('pos:authenticated', () => {
        beginSession().catch(error => setSyncMessage(error.message));
    });
    document.addEventListener('pos:signedout', () => {
        if (stopRealtime) stopRealtime();
        userId = 0;
        stocks = [];
        sales = [];
        transactions = [];
        byId('stock-history-rows').replaceChildren();
        byId('stock-history-message').textContent = 'Sign in to view stock movement history.';
        settings = {};
        renderStocks();
        renderTransactions();
        applyShopProfile();
        renderReport(localReport());
        renderNotifications();
        byId('transaction-detail-status').textContent = '—';
        byId('transaction-detail-total').textContent = '—';
        byId('transaction-detail-paid').textContent = '—';
        setSyncMessage('Sign in to load business data.');
    });
    if (currentUserId()) {
        beginSession().catch(error => setSyncMessage(error.message));
    }
}
