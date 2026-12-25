package com.soundarya.mobile;

import android.content.Intent;
import android.os.Bundle;
import android.speech.RecognizerIntent;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;

import org.json.JSONObject;

import java.util.ArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Primary chat, voice, status, and Emergency STOP screen for SOUNDARYA MOBILE.
 */
public class MainActivity extends AppCompatActivity {

    private SecureStore store;
    private ExecutorService executor;

    private TextView txtConnectionStatus;
    private TextView txtSystemStatus;
    private TextView txtTranscript;
    private ScrollView scrollTranscript;
    private EditText edtCommand;

    private final ActivityResultLauncher<Intent> voiceLauncher =
            registerForActivityResult(new ActivityResultContracts.StartActivityForResult(), result -> {
                if (result.getResultCode() == RESULT_OK && result.getData() != null) {
                    ArrayList<String> matches = result.getData().getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
                    if (matches != null && !matches.isEmpty()) {
                        String spoken = matches.get(0);
                        edtCommand.setText(spoken);
                        sendLaptopCommand(spoken);
                    }
                }
            });

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        store = new SecureStore(this);
        executor = Executors.newSingleThreadExecutor();

        txtConnectionStatus = findViewById(R.id.txtConnectionStatus);
        txtSystemStatus = findViewById(R.id.txtSystemStatus);
        txtTranscript = findViewById(R.id.txtTranscript);
        scrollTranscript = findViewById(R.id.scrollTranscript);
        edtCommand = findViewById(R.id.edtCommand);

        Button btnSend = findViewById(R.id.btnSend);
        Button btnVoice = findViewById(R.id.btnVoice);
        Button btnPair = findViewById(R.id.btnPair);
        Button btnStop = findViewById(R.id.btnEmergencyStop);

        btnSend.setOnClickListener(v -> {
            String cmd = edtCommand.getText().toString().trim();
            if (!cmd.isEmpty()) {
                edtCommand.setText("");
                sendLaptopCommand(cmd);
            }
        });

        edtCommand.setOnEditorActionListener((v, actionId, event) -> {
            if (actionId == EditorInfo.IME_ACTION_SEND) {
                btnSend.performClick();
                return true;
            }
            return false;
        });

        btnVoice.setOnClickListener(v -> startVoiceCapture());
        btnPair.setOnClickListener(v -> startActivity(new Intent(this, PairActivity.class)));
        btnStop.setOnClickListener(v -> triggerEmergencyStop());

        findViewById(R.id.btnQuickVscode).setOnClickListener(v -> sendLaptopAction("open_application", "app_name", "Visual Studio Code"));
        findViewById(R.id.btnQuickCalc).setOnClickListener(v ->
                sendLaptopCommand("Open Visual Studio Code, create a new Python file named main.py, write a calculator program, and save it on my Desktop."));
        findViewById(R.id.btnQuickBattery).setOnClickListener(v -> refreshSystemStatus());
        findViewById(R.id.btnQuickDocs).setOnClickListener(v -> sendLaptopAction("open_folder", "folder_name", "Documents"));
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshConnectionHealth();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (executor != null) {
            executor.shutdownNow();
        }
    }

    private void startVoiceCapture() {
        try {
            Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_PROMPT, "Speak a command for SOUNDARYA...");
            voiceLauncher.launch(intent);
        } catch (Exception e) {
            Toast.makeText(this, "Voice recognition is unavailable on this device.", Toast.LENGTH_SHORT).show();
        }
    }

    private void refreshConnectionHealth() {
        if (!store.isPaired()) {
            txtConnectionStatus.setText("Laptop: Not paired");
            return;
        }
        String url = store.getServerUrl();
        executor.execute(() -> {
            try {
                ApiClient.ApiResponse res = ApiClient.getHealth(url);
                JSONObject json = res.toJson();
                String os = json.optString("os", "Unknown OS");
                String mode = json.optString("control_mode", "assisted").toUpperCase();
                boolean stopped = json.optBoolean("emergency_stop", false);
                runOnUiThread(() -> txtConnectionStatus.setText(
                        stopped ? "Laptop: EMERGENCY STOP" : ("Connected · " + os + " · " + mode)
                ));
            } catch (Exception e) {
                runOnUiThread(() -> txtConnectionStatus.setText("Laptop: Unreachable"));
            }
        });
    }

    private void refreshSystemStatus() {
        if (!ensurePaired()) return;
        executor.execute(() -> {
            try {
                ApiClient.ApiResponse res = ApiClient.executeAction(
                        store.getServerUrl(), store.getBearerToken(), "get_system_status", new JSONObject());
                String msg = res.toJson().optString("message", res.body);
                runOnUiThread(() -> {
                    txtSystemStatus.setText(msg);
                    appendLine("SOUNDARYA", msg);
                });
            } catch (Exception e) {
                runOnUiThread(() -> appendLine("ERROR", "Could not fetch laptop status: " + e.getMessage()));
            }
        });
    }

    private void sendLaptopAction(String action, String paramKey, String paramValue) {
        if (!ensurePaired()) return;
        appendLine("YOU", action + ": " + paramValue);
        executor.execute(() -> {
            try {
                JSONObject params = new JSONObject();
                params.put(paramKey, paramValue);
                ApiClient.ApiResponse res = ApiClient.executeAction(
                        store.getServerUrl(), store.getBearerToken(), action, params);
                String msg = res.toJson().optString("message", res.body);
                runOnUiThread(() -> appendLine(res.isOk() ? "SOUNDARYA" : "BLOCKED", msg));
            } catch (Exception e) {
                runOnUiThread(() -> appendLine("ERROR", "Action failed: " + e.getMessage()));
            }
        });
    }

    private void sendLaptopCommand(String command) {
        if (!ensurePaired()) return;
        appendLine("YOU", command);
        executor.execute(() -> {
            try {
                ApiClient.ApiResponse res = ApiClient.sendCommand(
                        store.getServerUrl(), store.getBearerToken(), command);
                JSONObject json = res.toJson();
                String msg = json.optString("message", json.optString("error", res.body));
                runOnUiThread(() -> appendLine(res.isOk() ? "SOUNDARYA" : "NOTICE", msg));
            } catch (Exception e) {
                runOnUiThread(() -> appendLine("ERROR", "Command failed: " + e.getMessage()));
            }
        });
    }

    private void triggerEmergencyStop() {
        if (!ensurePaired()) return;
        executor.execute(() -> {
            try {
                ApiClient.ApiResponse res = ApiClient.emergencyStop(store.getServerUrl(), store.getBearerToken());
                String msg = res.toJson().optString("message", "Emergency STOP sent.");
                runOnUiThread(() -> {
                    txtConnectionStatus.setText("Laptop: EMERGENCY STOP");
                    appendLine("STOP", msg);
                });
            } catch (Exception e) {
                runOnUiThread(() -> appendLine("ERROR", "STOP failed: " + e.getMessage()));
            }
        });
    }

    private boolean ensurePaired() {
        if (!store.isPaired()) {
            Toast.makeText(this, "Please pair with your laptop first.", Toast.LENGTH_SHORT).show();
            startActivity(new Intent(this, PairActivity.class));
            return false;
        }
        return true;
    }

    private void appendLine(String sender, String message) {
        txtTranscript.append("\n[" + sender + "]\n" + message + "\n");
        scrollTranscript.post(() -> scrollTranscript.fullScroll(ScrollView.FOCUS_DOWN));
    }
}
