package com.soundarya.mobile;

import android.os.Bundle;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AppCompatActivity;

import org.json.JSONObject;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Secure pairing activity connecting SOUNDARYA MOBILE to the laptop's Local Device Agent.
 */
public class PairActivity extends AppCompatActivity {

    private SecureStore store;
    private ExecutorService executor;

    private EditText edtServerUrl;
    private EditText edtDeviceName;
    private EditText edtBearerToken;
    private TextView txtPairingInfo;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_pair);

        store = new SecureStore(this);
        executor = Executors.newSingleThreadExecutor();

        edtServerUrl = findViewById(R.id.edtServerUrl);
        edtDeviceName = findViewById(R.id.edtDeviceName);
        edtBearerToken = findViewById(R.id.edtBearerToken);
        txtPairingInfo = findViewById(R.id.txtPairingInfo);

        edtServerUrl.setText(store.getServerUrl());
        edtDeviceName.setText(store.getDeviceName());

        Button btnRequest = findViewById(R.id.btnRequestPairing);
        Button btnSave = findViewById(R.id.btnSaveConnection);

        btnRequest.setOnClickListener(v -> requestCode());
        btnSave.setOnClickListener(v -> saveAndVerify());
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (executor != null) {
            executor.shutdownNow();
        }
    }

    private void requestCode() {
        String url = edtServerUrl.getText().toString().trim();
        String name = edtDeviceName.getText().toString().trim();
        if (!url.startsWith("https://")) {
            Toast.makeText(this, "Use an https:// URL (e.g. Tailscale HTTPS).", Toast.LENGTH_LONG).show();
            return;
        }
        store.setServerUrl(url);
        store.setDeviceName(name);
        String deviceId = store.getDeviceId();

        executor.execute(() -> {
            try {
                ApiClient.ApiResponse res = ApiClient.requestPairing(store.getServerUrl(), deviceId, store.getDeviceName());
                JSONObject json = res.toJson();
                if (res.isOk()) {
                    String code = json.optString("pairing_code", "------");
                    runOnUiThread(() -> txtPairingInfo.setText(
                            "Pairing Code: " + code + "\n" +
                            "Device ID: " + deviceId + "\n\n" +
                            "On your laptop, approve this request locally via POST /agent/pair/approve " +
                            "with device_id and pairing_code, then paste the issued bearer token below."
                    ));
                } else {
                    String err = json.optString("error", res.body);
                    runOnUiThread(() -> txtPairingInfo.setText("Pairing request failed: " + err));
                }
            } catch (Exception e) {
                runOnUiThread(() -> txtPairingInfo.setText("Connection error: " + e.getMessage()));
            }
        });
    }

    private void saveAndVerify() {
        String url = edtServerUrl.getText().toString().trim();
        String token = edtBearerToken.getText().toString().trim();
        if (!url.startsWith("https://") || token.isEmpty()) {
            Toast.makeText(this, "Enter an https:// URL and your approved bearer token.", Toast.LENGTH_SHORT).show();
            return;
        }
        store.setServerUrl(url);
        store.setBearerToken(token);

        executor.execute(() -> {
            try {
                ApiClient.ApiResponse res = ApiClient.executeAction(
                        store.getServerUrl(), store.getBearerToken(), "get_system_status", new JSONObject());
                if (res.isOk()) {
                    runOnUiThread(() -> {
                        Toast.makeText(this, "Paired and verified successfully!", Toast.LENGTH_SHORT).show();
                        finish();
                    });
                } else {
                    runOnUiThread(() -> txtPairingInfo.setText(
                            "Verification failed (HTTP " + res.statusCode + "). Check that your token is approved."));
                }
            } catch (Exception e) {
                runOnUiThread(() -> txtPairingInfo.setText("Verification error: " + e.getMessage()));
            }
        });
    }
}
