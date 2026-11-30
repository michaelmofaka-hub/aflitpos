const profileButtons = document.querySelectorAll('[data-settings-panel]');
const settingsPanel = document.getElementById('settingshow');
const settingsPage = document.querySelector('.settingspage');
const backButton = document.getElementById('back');

function openSettingsPanel(button) {
    const panel = document.getElementById(button.dataset.settingsPanel);
    if (!panel) throw new Error(`Unknown settings panel: ${button.dataset.settingsPanel}`);

    document.querySelectorAll('.settings-detail').forEach(item => {
        item.hidden = true;
    });
    panel.hidden = false;
    settingsPanel.classList.add('active');
    settingsPanel.classList.remove('inactive');
    settingsPage.classList.add('inactive');
}

profileButtons.forEach(button => {
    button.addEventListener('click', () => openSettingsPanel(button));
    button.addEventListener('keydown', event => {
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            openSettingsPanel(button);
        }
    });
});

backButton.addEventListener('click', () => {
    document.querySelectorAll('.settings-detail').forEach(panel => {
        panel.hidden = true;
    });
    settingsPanel.classList.remove('active');
    settingsPanel.classList.add('inactive');
    settingsPage.classList.remove('inactive');
});

document.getElementById('menu').addEventListener('click', () => {
    document.querySelector('.navigation > ul').classList.toggle('active');
});

document.getElementById('aside').addEventListener('click', () => {
    document.querySelector('.sidebar').classList.toggle('active');
});
