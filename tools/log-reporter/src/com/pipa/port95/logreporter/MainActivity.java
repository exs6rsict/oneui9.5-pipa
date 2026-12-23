package com.pipa.port95.logreporter;

import android.Manifest;
import android.app.Activity;
import android.content.ClipData;
import android.content.ContentResolver;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.widget.Button;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;

import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.OutputStream;

/** Tablet UI for OneUI95 Log Reporter: privileged shell collection with optional su toggle. */
public final class MainActivity extends Activity implements View.OnClickListener, LogCollector.Listener {

    private static final int REQ_SAVE = 1;

    private interface Job {
        void run() throws Exception;
    }

    private TextView statusPill;
    private TextView zipStatus;
    private TextView stepStatus;
    private ProgressBar progressBar;
    private Button btnCollect;
    private Button btnShare;
    private Button btnSave;
    private Switch switchRoot;
    private View rowRootToggle;
    private TextView consoleText;
    private ScrollView consoleScroll;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.activity_main);

        statusPill = (TextView) findViewById(R.id.status_pill);
        zipStatus = (TextView) findViewById(R.id.zip_status);
        stepStatus = (TextView) findViewById(R.id.step_status);
        progressBar = (ProgressBar) findViewById(R.id.progress_bar);
        btnCollect = (Button) findViewById(R.id.btn_collect);
        btnShare = (Button) findViewById(R.id.btn_share);
        btnSave = (Button) findViewById(R.id.btn_save);
        switchRoot = (Switch) findViewById(R.id.switch_root);
        rowRootToggle = findViewById(R.id.row_root_toggle);
        consoleText = (TextView) findViewById(R.id.console_text);
        consoleScroll = (ScrollView) findViewById(R.id.console_scroll);

        btnCollect.setOnClickListener(this);
        btnShare.setOnClickListener(this);
        btnSave.setOnClickListener(this);
        rowRootToggle.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                if (switchRoot.isEnabled()) {
                    switchRoot.toggle();
                }
            }
        });

        refreshPermissionStatus();
        refreshZipStatus();
        setBusy(false);

        appendLine(getString(R.string.console_dir, ZipProvider.dir(this).getAbsolutePath()));
        boolean readLogs = hasPermission(Manifest.permission.READ_LOGS);
        boolean dump = hasPermission(Manifest.permission.DUMP);
        appendLine(getString(R.string.console_perm_detail,
            getString(readLogs ? R.string.perm_granted : R.string.perm_denied),
            getString(dump ? R.string.perm_granted : R.string.perm_denied)));
        File last = ZipProvider.latest(this);
        appendLine(last != null
            ? getString(R.string.zip_latest_info, last.getName(), Math.max(1L, last.length() / 1024L))
            : getString(R.string.zip_none));
    }

    @Override
    public void onClick(View v) {
        if (v == btnCollect) {
            final boolean tryRoot = switchRoot.isChecked();
            progressBar.setMax(LogCollector.sectionsForMode(tryRoot).length);
            progressBar.setProgress(0);
            stepStatus.setText(R.string.btn_collecting);
            runInBackground(new Job() {
                @Override
                public void run() throws Exception {
                    new LogCollector(ZipProvider.dir(MainActivity.this), ownNames(), MainActivity.this).collect(tryRoot);
                    appendLine(getString(R.string.console_done_hint));
                }
            });
            return;
        }
        File zip = ZipProvider.latest(this);
        if (zip == null) {
            appendLine(getString(R.string.console_no_zip));
        } else if (v == btnShare) {
            Uri uri = ZipProvider.uriFor(zip);
            Intent send = new Intent(Intent.ACTION_SEND).setType(ZipProvider.MIME)
                .putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            send.setClipData(ClipData.newRawUri(zip.getName(), uri));
            startActivity(Intent.createChooser(send, getString(R.string.share_chooser_title, zip.getName())));
        } else if (v == btnSave) {
            startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType(ZipProvider.MIME).putExtra(Intent.EXTRA_TITLE, zip.getName()), REQ_SAVE);
        }
    }

    /** Names the user gave this tablet. If one cannot be read, the exception stops the collection before it leaks. */
    private String[] ownNames() {
        ContentResolver cr = getContentResolver();
        return new String[] {
            Settings.Global.getString(cr, "device_name"),
            Settings.System.getString(cr, "device_name"),
            Settings.Secure.getString(cr, "bluetooth_name"),
        };
    }

    @Override
    protected void onActivityResult(int request, int result, final Intent data) {
        final File zip = ZipProvider.latest(this);
        if (request != REQ_SAVE || result != RESULT_OK || data == null || data.getData() == null || zip == null) {
            return;
        }
        runInBackground(new Job() {
            @Override
            public void run() throws Exception {
                InputStream in = new FileInputStream(zip);
                try {
                    OutputStream out = getContentResolver().openOutputStream(data.getData());
                    if (out == null) {
                        throw new IllegalStateException(String.valueOf(data.getData()));
                    }
                    try {
                        LogCollector.copy(in, out);
                    } finally {
                        out.close();
                    }
                } finally {
                    in.close();
                }
                appendLine(getString(R.string.console_saved, String.valueOf(data.getData())));
            }
        });
    }

    @Override
    public void onStart(final boolean tryRoot, final String dirPath) {
        appendLine(getString(
            tryRoot ? R.string.console_start_root : R.string.console_start_privileged, dirPath));
    }

    @Override
    public void onRootResult(final boolean tryRoot, final boolean granted, final int exitCode) {
        if (!tryRoot) {
            appendLine(getString(R.string.console_root_skipped));
        } else if (granted) {
            appendLine(getString(R.string.console_root_granted, exitCode));
        } else {
            appendLine(getString(R.string.console_root_denied, exitCode));
        }
    }

    @Override
    public void onSection(final int index, final int total, final String entryName) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                progressBar.setMax(total);
                progressBar.setProgress(index);
                stepStatus.setText(getString(R.string.step_collecting, index, total, entryName));
            }
        });
        appendLine(getString(R.string.console_section, index, total, entryName));
    }

    @Override
    public void onZipReady(final File zip, final long bytes) {
        final long kib = Math.max(1L, bytes / 1024L);
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                progressBar.setProgress(progressBar.getMax());
                stepStatus.setText(getString(R.string.step_done, kib));
                refreshZipStatus();
            }
        });
        appendLine(getString(R.string.console_zip_ready, zip.getAbsolutePath(), kib));
    }

    @Override
    public void onDownloadCopy(final boolean ok, final String path, final int exitCode) {
        appendLine(ok ? getString(R.string.console_download_ok, path)
            : getString(R.string.console_download_fail, path, exitCode));
    }

    private boolean hasPermission(String perm) {
        return checkSelfPermission(perm) == PackageManager.PERMISSION_GRANTED;
    }

    private void refreshPermissionStatus() {
        boolean privileged = hasPermission(Manifest.permission.READ_LOGS)
            && hasPermission(Manifest.permission.DUMP);
        statusPill.setText(privileged ? R.string.mode_privileged_active : R.string.mode_standard_shell);
        statusPill.setBackgroundResource(privileged ? R.drawable.bg_pill_ok : R.drawable.bg_pill);
        statusPill.setTextColor(getColor(privileged ? R.color.status_ok_fg : R.color.status_warn_fg));
    }

    private void refreshZipStatus() {
        File last = ZipProvider.latest(this);
        if (last != null) {
            zipStatus.setText(getString(
                R.string.zip_latest_info, last.getName(), Math.max(1L, last.length() / 1024L)));
        } else {
            zipStatus.setText(R.string.zip_none);
        }
    }

    private void appendLine(final String line) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                consoleText.append(line + "\n");
                consoleScroll.post(new Runnable() {
                    @Override
                    public void run() {
                        consoleScroll.fullScroll(View.FOCUS_DOWN);
                    }
                });
            }
        });
    }

    private void runInBackground(final Job job) {
        setBusy(true);
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    job.run();
                } catch (final Exception e) {
                    final String msg = e.getMessage() != null ? e.getMessage() : e.toString();
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            stepStatus.setText(getString(R.string.step_failed, msg));
                        }
                    });
                    appendLine(getString(R.string.console_error, String.valueOf(e)));
                } finally {
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            setBusy(false);
                        }
                    });
                }
            }
        }, "log-reporter").start();
    }

    private void setBusy(boolean busy) {
        btnCollect.setEnabled(!busy);
        btnCollect.setText(busy ? R.string.btn_collecting : R.string.btn_collect);
        switchRoot.setEnabled(!busy);
        rowRootToggle.setEnabled(!busy);
        boolean hasZip = !busy && ZipProvider.latest(this) != null;
        btnShare.setEnabled(hasZip);
        btnSave.setEnabled(hasZip);
    }
}
