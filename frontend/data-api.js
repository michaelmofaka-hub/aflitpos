import {
    enqueue,
    getStockAlias,
    queuedMutations,
    removeQueuedMutation,
    replaceCachedStockId,
    saveStockAlias,
    updateQueuedMutation,
} from './offline-store.js';

const DEFAULT_API_BASE = ['localhost', '127.0.0.1'].includes(window.location.hostname)
    ? 'http://127.0.0.1:8000'
    : 'https://aflitpos.onrender.com';

export const API_BASE = window.POS_API_BASE || DEFAULT_API_BASE;

export class HttpError extends Error {
    constructor(message, status) {
        super(message);
        this.status = status;
    }
}

function errorMessage(detail, status) {
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
        return detail.map(item => item.msg || JSON.stringify(item)).join('; ');
    }
    return `Request failed with status ${status}.`;
}

export async function apiRequest(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (options.body !== undefined) headers.set('Content-Type', 'application/json');

    const token = sessionStorage.getItem('pos_access_token');
    if (token) headers.set('Authorization', `Bearer ${token}`);

    const response = await fetch(`${API_BASE}${path}`, {
        method: options.method || 'GET',
        headers,
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
    const text = await response.text();
    let data = null;
    if (text) {
        try {
            data = JSON.parse(text);
        } catch {
            throw new Error('The server returned an invalid response.');
        }
    }
    if (!response.ok) {
        throw new HttpError(errorMessage(data?.detail, response.status), response.status);
    }
    return data;
}

export async function saveMutation(userId, mutation) {
    if (!navigator.onLine) {
        return { queued: true, record: await enqueue(userId, mutation) };
    }

    try {
        return {
            queued: false,
            data: await apiRequest(mutation.path, {
                method: mutation.method,
                body: mutation.body,
            }),
        };
    } catch (error) {
        if (!(error instanceof TypeError)) throw error;
        return { queued: true, record: await enqueue(userId, mutation) };
    }
}

async function resolveStockReferences(userId, value) {
    if (Array.isArray(value)) {
        return Promise.all(value.map(item => resolveStockReferences(userId, item)));
    }
    if (!value || typeof value !== 'object') return value;

    const resolved = {};
    for (const [key, item] of Object.entries(value)) {
        if (key === 'stock_id' && typeof item === 'string') {
            resolved[key] = await getStockAlias(userId, item) || item;
        } else {
            resolved[key] = await resolveStockReferences(userId, item);
        }
    }
    return resolved;
}

export async function syncQueuedMutations(userId) {
    const records = await queuedMutations(userId);
    let synced = 0;
    let error = '';

    for (const record of records) {
        try {
            const body = await resolveStockReferences(userId, record.body);
            const data = await apiRequest(record.path, {
                method: record.method,
                body,
            });
            if (record.localId && data?.stock_id) {
                await saveStockAlias(userId, record.localId, data.stock_id);
                await replaceCachedStockId(userId, record.localId, data.stock_id);
            }
            await removeQueuedMutation(record.id);
            synced += 1;
        } catch (syncError) {
            error = syncError instanceof Error ? syncError.message : 'Sync failed.';
            record.error = error;
            await updateQueuedMutation(record);
            break;
        }
    }

    return { synced, remaining: records.length - synced, error };
}

export function connectRealtime(onUpdate, onStatus) {
    let socket;

    const disconnect = () => {
        if (socket) {
            socket.disconnect();
            socket = undefined;
        }
        onStatus(false);
    };

    const connect = () => {
        const token = sessionStorage.getItem('pos_access_token');
        if (!navigator.onLine || !token || typeof window.io !== 'function') {
            disconnect();
            if (navigator.onLine && token && typeof window.io !== 'function') {
                onStatus(false, 'Socket.IO client is unavailable.');
            }
            return;
        }
        if (socket?.connected) return;

        socket = window.io(API_BASE, {
            auth: { token },
            reconnection: true,
        });
        socket.on('connect', () => onStatus(true));
        socket.on('disconnect', () => onStatus(false));
        socket.on('connect_error', error => onStatus(false, error.message));
        socket.on('data:update', onUpdate);
    };

    window.addEventListener('online', connect);
    window.addEventListener('offline', disconnect);
    connect();

    return () => {
        window.removeEventListener('online', connect);
        window.removeEventListener('offline', disconnect);
        disconnect();
    };
}
