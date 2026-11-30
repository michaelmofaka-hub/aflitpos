const DATABASE_NAME = 'aflit-pos-data';
const DATABASE_VERSION = 1;

let databasePromise;

function openDatabase() {
    if (!databasePromise) {
        databasePromise = new Promise((resolve, reject) => {
            const request = indexedDB.open(DATABASE_NAME, DATABASE_VERSION);
            request.onupgradeneeded = () => {
                const database = request.result;
                database.createObjectStore('cache', { keyPath: 'key' });
                database.createObjectStore('queue', { keyPath: 'id' });
                database.createObjectStore('aliases', { keyPath: 'key' });
            };
            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
        });
    }
    return databasePromise;
}

async function storeRequest(name, mode, operation) {
    const database = await openDatabase();
    return new Promise((resolve, reject) => {
        const transaction = database.transaction(name, mode);
        const request = operation(transaction.objectStore(name));
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
        transaction.onabort = () => reject(transaction.error);
    });
}

function cacheKey(userId, resource) {
    return `${userId}:${resource}`;
}

export async function getCached(userId, resource) {
    const record = await storeRequest('cache', 'readonly', store =>
        store.get(cacheKey(userId, resource))
    );
    return record?.data;
}

export async function setCached(userId, resource, data) {
    await storeRequest('cache', 'readwrite', store =>
        store.put({
            key: cacheKey(userId, resource),
            data,
            updatedAt: Date.now(),
        })
    );
}

export function createClientId() {
    if (crypto.randomUUID) return crypto.randomUUID();
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    return Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
}

export async function enqueue(userId, mutation) {
    const record = {
        id: createClientId(),
        userId,
        ...mutation,
        createdAt: Date.now(),
        error: '',
    };
    await storeRequest('queue', 'readwrite', store => store.put(record));
    return record;
}

export async function queuedMutations(userId) {
    const records = await storeRequest('queue', 'readonly', store => store.getAll());
    return records
        .filter(record => record.userId === userId)
        .sort((left, right) => left.createdAt - right.createdAt);
}

export async function updateQueuedMutation(record) {
    await storeRequest('queue', 'readwrite', store => store.put(record));
}

export async function removeQueuedMutation(id) {
    await storeRequest('queue', 'readwrite', store => store.delete(id));
}

export async function saveStockAlias(userId, localId, stockId) {
    await storeRequest('aliases', 'readwrite', store =>
        store.put({
            key: `${userId}:${localId}`,
            stockId,
        })
    );
}

export async function getStockAlias(userId, localId) {
    const alias = await storeRequest('aliases', 'readonly', store =>
        store.get(`${userId}:${localId}`)
    );
    return alias?.stockId;
}

export async function replaceCachedStockId(userId, localId, stockId) {
    const stocks = await getCached(userId, 'stocks');
    if (!Array.isArray(stocks)) return;
    await setCached(
        userId,
        'stocks',
        stocks.map(stock => stock.local_id === localId
            ? { ...stock, stock_id: stockId, local_id: undefined }
            : stock)
    );
}
