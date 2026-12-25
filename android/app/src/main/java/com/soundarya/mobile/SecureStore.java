package com.soundarya.mobile;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.UUID;

/**
 * Local connection credential store for SOUNDARYA MOBILE.
 * Stores laptop URL, stable device ID, and approved bearer token.
 * Note: For production Play Store builds, migrate to EncryptedSharedPreferences.
 */
public class SecureStore {
    private static final String PREFS_NAME = "soundarya_mobile_prefs";
    private static final String KEY_SERVER_URL = "server_url";
    private static final String KEY_DEVICE_ID = "device_id";
    private static final String KEY_DEVICE_NAME = "device_name";
    private static final String KEY_BEARER_TOKEN = "bearer_token";

    private final SharedPreferences prefs;

    public SecureStore(Context context) {
        this.prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }

    public String getServerUrl() {
        return prefs.getString(KEY_SERVER_URL, "");
    }

    public void setServerUrl(String url) {
        String cleaned = url == null ? "" : url.trim();
        while (cleaned.endsWith("/")) {
            cleaned = cleaned.substring(0, cleaned.length() - 1);
        }
        prefs.edit().putString(KEY_SERVER_URL, cleaned).apply();
    }

    public String getDeviceId() {
        String existing = prefs.getString(KEY_DEVICE_ID, "");
        if (existing.isEmpty()) {
            existing = "android-" + UUID.randomUUID().toString().substring(0, 8);
            prefs.edit().putString(KEY_DEVICE_ID, existing).apply();
        }
        return existing;
    }

    public String getDeviceName() {
        return prefs.getString(KEY_DEVICE_NAME, "Android Phone");
    }

    public void setDeviceName(String name) {
        prefs.edit().putString(KEY_DEVICE_NAME, name == null ? "Android Phone" : name.trim()).apply();
    }

    public String getBearerToken() {
        return prefs.getString(KEY_BEARER_TOKEN, "");
    }

    public void setBearerToken(String token) {
        prefs.edit().putString(KEY_BEARER_TOKEN, token == null ? "" : token.trim()).apply();
    }

    public boolean isPaired() {
        return !getServerUrl().isEmpty() && !getBearerToken().isEmpty();
    }
}
