// Configuración pública de Supabase para Baby Shopp (solo URL y Publishable Key; nunca claves secretas)
window.BABY_SHOPP_SUPABASE = Object.freeze({
  url: 'https://yrkgmevfedudvkpeezlc.supabase.co',
  publishableKey: 'sb_publishable_nwxPNveuWS82OIv1vQPUHg_7okGCO94',
  bucket: 'productos',
});

(function initSupabaseHelper() {
  let cachedClient = null;

  window.getBabyShoppSupabase = function getBabyShoppSupabase() {
    if (cachedClient) return cachedClient;
    const cfg = window.BABY_SHOPP_SUPABASE;
    if (!cfg || !cfg.url || !cfg.publishableKey) return null;
    if (!window.supabase || typeof window.supabase.createClient !== 'function') return null;
    cachedClient = window.supabase.createClient(cfg.url, cfg.publishableKey, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: false,
      },
    });
    return cachedClient;
  };
})();
