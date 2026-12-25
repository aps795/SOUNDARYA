package com.soundarya.mobile;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * Minimal zero-dependency HTTP client communicating with the SOUNDARYA Local Device Agent.
 * Uses Bearer token authentication for every protected endpoint.
 */
public class ApiClient {

    public static class ApiResponse {
        public final int statusCode;
        public final String body;

        public ApiResponse(int statusCode, String body) {
            this.statusCode = statusCode;
            this.body = body;
        }

        public boolean isOk() {
            return statusCode >= 200 && statusCode < 300;
        }

        public JSONObject toJson() {
            try {
                return new JSONObject(body);
            } catch (Exception e) {
                return new JSONObject();
            }
        }
    }

    public static ApiResponse request(String baseUrl, String path, String method, String bearerToken, JSONObject payload) throws Exception {
        URL url = new URL(baseUrl + path);
        HttpURLConnection conn = (HttpURLConnection) url.openConnection();
        conn.setRequestMethod(method);
        conn.setConnectTimeout(7000);
        conn.setReadTimeout(15000);
        conn.setRequestProperty("Accept", "application/json");

        if (bearerToken != null && !bearerToken.isEmpty()) {
            conn.setRequestProperty("Authorization", "Bearer " + bearerToken);
        }

        if (payload != null) {
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json; charset=UTF-8");
            byte[] bytes = payload.toString().getBytes(StandardCharsets.UTF_8);
            try (OutputStream os = conn.getOutputStream()) {
                os.write(bytes);
            }
        }

        int code = conn.getResponseCode();
        InputStream stream = (code >= 200 && code < 400) ? conn.getInputStream() : conn.getErrorStream();
        StringBuilder sb = new StringBuilder();
        if (stream != null) {
            try (BufferedReader br = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) {
                    sb.append(line);
                }
            }
        }
        conn.disconnect();
        return new ApiResponse(code, sb.toString());
    }

    public static ApiResponse getHealth(String baseUrl) throws Exception {
        return request(baseUrl, "/agent/health", "GET", null, null);
    }

    public static ApiResponse requestPairing(String baseUrl, String deviceId, String deviceName) throws Exception {
        JSONObject payload = new JSONObject();
        payload.put("device_id", deviceId);
        payload.put("device_name", deviceName);
        return request(baseUrl, "/agent/pair/request", "POST", null, payload);
    }

    public static ApiResponse sendCommand(String baseUrl, String token, String command) throws Exception {
        JSONObject payload = new JSONObject();
        payload.put("command", command);
        return request(baseUrl, "/agent/command", "POST", token, payload);
    }

    public static ApiResponse executeAction(String baseUrl, String token, String action, JSONObject params) throws Exception {
        JSONObject payload = new JSONObject();
        payload.put("action", action);
        payload.put("params", params == null ? new JSONObject() : params);
        return request(baseUrl, "/agent/execute", "POST", token, payload);
    }

    public static ApiResponse emergencyStop(String baseUrl, String token) throws Exception {
        return request(baseUrl, "/agent/stop", "POST", token, new JSONObject());
    }
}
