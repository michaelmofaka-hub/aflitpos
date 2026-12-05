import { validate } from './validate.js';
import { API_BASE, apiRequest } from './data-api.js';
import { initializePosData } from './pos-data.js';

const sidebarItems = document.querySelectorAll('.sidebar-content');
const sections = document.querySelectorAll('.sectionDiv');

function activateSection(item) {
    const section = document.querySelector(item.dataset.target);
    if (!section) return;

    sections.forEach(entry => entry.classList.remove('active'));
    sidebarItems.forEach(entry => entry.classList.remove('active'));
    section.classList.add('active');
    if (item.classList.contains('sidebar-content')) item.classList.add('active');
}

function closeNavigationPanels() {
    document.querySelector('.navigation > ul').classList.remove('active');
    document.querySelector('.sidebar').classList.remove('active');
}

const menuButton = document.getElementById('menu');
const headerMenu = document.querySelector('.navigation > ul');

if (menuButton && headerMenu) {
    menuButton.setAttribute('aria-controls', 'header-navigation');
    menuButton.setAttribute('aria-expanded', 'false');
    headerMenu.id = 'header-navigation';

    menuButton.addEventListener('click', event => {
        event.stopPropagation();
        const isOpen = headerMenu.classList.toggle('active');
        menuButton.setAttribute('aria-expanded', String(isOpen));
    });

    headerMenu.addEventListener('click', event => {
        if (event.target.closest('.nav-link')) {
            headerMenu.classList.remove('active');
            menuButton.setAttribute('aria-expanded', 'false');
        }
    });

    document.addEventListener('click', event => {
        if (!event.target.closest('.navigation')) {
            headerMenu.classList.remove('active');
            menuButton.setAttribute('aria-expanded', 'false');
        }
    });

    window.addEventListener('resize', () => {
        if (window.innerWidth > 966) {
            headerMenu.classList.remove('active');
            menuButton.setAttribute('aria-expanded', 'false');
        }
    });
}

sidebarItems.forEach(item => {
    item.addEventListener('click', () => {
        activateSection(item);
        closeNavigationPanels();
    });
});

document.querySelectorAll('.navigation > ul > li').forEach(item => {
    item.addEventListener('click', () => {
        activateSection(item);
        closeNavigationPanels();
    });
});

const notificationButton = document.getElementById('notifications');
notificationButton.addEventListener('click', () => {
    const notificationNav = document.querySelector('.sidebar-content[data-target="#notification-center"]');
    if (notificationNav) activateSection(notificationNav);
    closeNavigationPanels();
});

const activeSection = document.querySelector('.sidebar-content.active') || sidebarItems[0];
if (activeSection) activateSection(activeSection);

const userSection = document.querySelector('.usersection');
const signupForm = document.getElementById('user_container');
const loginForm = document.getElementById('user_container_login');
const forgotForm = document.getElementById('form_forgot');
const accountButton = document.getElementById('account');

function setAuthVisible(visible) {
    userSection.style.display = visible ? 'flex' : 'none';
    document.body.classList.toggle('auth-open', visible);

    // Lock pointer interaction on the application while keeping the auth
    // panel and every control inside it fully interactive.
    document.body.style.pointerEvents = visible ? 'none' : '';
    userSection.style.pointerEvents = visible ? 'auto' : '';
    userSection.setAttribute('aria-modal', visible ? 'true' : 'false');
    userSection.setAttribute('role', 'dialog');
}

function showLogin() {
    setAuthVisible(true);
    signupForm.style.display = 'none';
    loginForm.style.display = 'flex';
    forgotForm.style.display = 'none';
}

accountButton.textContent = sessionStorage.getItem('pos_access_token') ? 'sign out' : 'sign in';
accountButton.addEventListener('click', async () => {
    const token = sessionStorage.getItem('pos_access_token');
    if (!token) {
        showLogin();
        return;
    }

    accountButton.disabled = true;
    try {
        await apiRequest('/users/logout/', { method: 'POST' });
        sessionStorage.removeItem('pos_access_token');
        sessionStorage.removeItem('pos_user_id');
        accountButton.textContent = 'sign in';
        document.dispatchEvent(new Event('pos:signedout'));
    } catch (error) {
        document.getElementById('login-message').textContent =
            `Signed out locally; server revocation failed: ${error.message}`;
        sessionStorage.removeItem('pos_access_token');
        sessionStorage.removeItem('pos_user_id');
        accountButton.textContent = 'sign in';
        document.dispatchEvent(new Event('pos:signedout'));
    } finally {
        accountButton.disabled = false;
    }
});

document.getElementById('show_signup').addEventListener('click', event => {
    event.preventDefault();
    loginForm.style.display = 'none';
    signupForm.style.display = 'flex';
});
document.getElementById('show_login').addEventListener('click', event => {
    event.preventDefault();
    signupForm.style.display = 'none';
    loginForm.style.display = 'flex';
});
document.getElementById('forgot_btn').addEventListener('click', event => {
    event.preventDefault();
    loginForm.style.display = 'none';
    forgotForm.style.display = 'flex';
});
document.getElementById('back_to_signup').addEventListener('click', event => {
    event.preventDefault();
    forgotForm.style.display = 'none';
    signupForm.style.display = 'flex';
});

validate(signupForm, `${API_BASE}/users/add/`);
loginForm.addEventListener('submit', async event => {
    event.preventDefault();
    const submit = loginForm.querySelector('.submit');
    const message = document.getElementById('login-message');
    submit.disabled = true;
    message.textContent = '';
    try {
        const data = await apiRequest('/users/login/', {
            method: 'POST',
            body: {
                email: document.getElementById('login-email').value.trim(),
                password: document.getElementById('login-password').value,
            },
        });
        if (!data.access_token || data.token_type !== 'bearer') {
            throw new Error('The server did not return a valid login session.');
        }
        sessionStorage.setItem('pos_access_token', data.access_token);
        sessionStorage.setItem('pos_user_id', String(data.user_id));
        accountButton.textContent = 'sign out';
        message.textContent = `Welcome, ${data.name}.`;
        loginForm.reset();
        setAuthVisible(false);
        document.dispatchEvent(new Event('pos:authenticated'));
    } catch (error) {
        message.textContent = error instanceof Error ? error.message : 'Login failed.';
    } finally {
        submit.disabled = false;
    }
});

const recoveryNotice = document.createElement('p');
recoveryNotice.setAttribute('role', 'status');
recoveryNotice.setAttribute('aria-live', 'polite');
forgotForm.appendChild(recoveryNotice);

forgotForm.addEventListener('submit', event => {
    event.preventDefault();
    recoveryNotice.textContent =
        'Password recovery is not available yet. Please contact the shop system administrator for account assistance.';
});

setAuthVisible(false);
initializePosData();
