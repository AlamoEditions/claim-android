(() => {
  'use strict';
  const local = ['127.0.0.1', 'localhost', ''].includes(location.hostname);
  const status = document.getElementById('share-status');
  const share = document.getElementById('share');
  const url = share.dataset.url;
  if (local) {
    document.getElementById('preview').hidden = false;
    for (const id of ['download', 'add-source', 'source-url', 'iphone-file']) {
      const link = document.getElementById(id);
      link.setAttribute('aria-disabled', 'true');
      link.removeAttribute('href');
      link.title = 'Disponible sur la page publique.';
    }
    document.getElementById('share-link').removeAttribute('href');
    share.disabled = true;
    status.textContent = 'Lien et QR préparés, pas encore actifs.';
    return;
  }

  // The iPhone release has its own schedule, independent of the Android manifest.
  async function showIphoneRelease() {
    const response = await fetch(document.getElementById('source-url').href, { cache: 'no-cache' });
    if (!response.ok) return;
    const source = await response.json();
    const app = source.apps.find(entry => entry.bundleIdentifier === 'com.claim.firstpath');
    const latest = app?.versions?.[0];
    if (!latest || !/^\d+\.\d+\.\d+$/.test(latest.version) ||
        !Number.isSafeInteger(latest.size) || latest.size <= 0) return;
    const file = new URL(latest.downloadURL);
    if (file.origin !== 'https://github.com' ||
        !file.pathname.startsWith('/AlamoEditions/claim-android/releases/download/') ||
        !file.pathname.endsWith('.ipa')) return;
    const megabytes = (latest.size / 1000000).toLocaleString('fr-FR', { maximumFractionDigits: 1 });
    document.getElementById('iphone-version').textContent = 'Claim ' + latest.version + ' · ' + megabytes + ' Mo';
    const download = document.getElementById('iphone-file');
    download.href = file.href;
    download.textContent = 'Télécharger l’IPA de Claim ' + latest.version;
  }
  // Keep the downloadable, versioned HTML fallback if the feed is unavailable.
  showIphoneRelease().catch(() => {});

  share.addEventListener('click', async () => {
    status.textContent = '';
    try {
      if (navigator.share) {
        await navigator.share({ title: 'Claim', text: 'Installer ou mettre à jour Claim sur iPhone et Android', url });
      } else if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(url);
        status.textContent = 'Lien copié. Tu peux le coller dans ton message.';
      } else {
        status.textContent = 'Maintiens le lien ci-dessous pour le copier.';
      }
    } catch (error) {
      if (error.name !== 'AbortError') status.textContent = 'Tu peux copier le lien affiché ci-dessous.';
    }
  });
})();
