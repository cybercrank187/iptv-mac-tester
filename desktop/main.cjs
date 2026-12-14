const { app, BrowserWindow, dialog, shell } = require('electron');
const path = require('node:path');

const appUrl = 'https://cybercrank187.github.io/iptv-mac-tester/';
const appUrlObject = new URL(appUrl);
const appPath = '/iptv-mac-tester/';

function isAppUrl(value) {
  if (!URL.canParse(value)) {
    return false;
  }

  const url = new URL(value);
  return url.origin === appUrlObject.origin && url.pathname.startsWith(appPath);
}

function openExternalUrl(value) {
  if (value.startsWith('https://') || value.startsWith('mailto:')) {
    void shell.openExternal(value).catch((error) => {
      console.error('Unable to open external link:', error);
    });
  }
}

function createWindow() {
  const window = new BrowserWindow({
    width: 1280,
    height: 900,
    minWidth: 900,
    minHeight: 650,
    show: false,
    autoHideMenuBar: true,
    icon: path.join(__dirname, '..', 'icons', 'icon-512.png'),
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  window.once('ready-to-show', () => window.show());

  window.webContents.on('will-navigate', (event, destination) => {
    if (!isAppUrl(destination)) {
      event.preventDefault();
      openExternalUrl(destination);
    }
  });

  window.webContents.on('will-redirect', (event, destination) => {
    if (!isAppUrl(destination)) {
      event.preventDefault();
      openExternalUrl(destination);
    }
  });

  window.webContents.setWindowOpenHandler(({ url }) => {
    openExternalUrl(url);
    return { action: 'deny' };
  });

  void window.loadURL(appUrl).catch((error) => {
    console.error('Unable to load the IPTV MAC Tester:', error);
    dialog.showErrorBox(
      'Verbindung fehlgeschlagen',
      'Der IPTV MAC Tester konnte nicht geladen werden. Bitte pruefe deine Internetverbindung.'
    );
  });
}

app.whenReady().then(() => {
  app.setName('IPTV MAC Tester');
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
