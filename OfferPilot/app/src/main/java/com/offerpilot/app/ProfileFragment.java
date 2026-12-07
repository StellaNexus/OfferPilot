package com.offerpilot.app;

import android.graphics.Color;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.TextView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.fragment.app.Fragment;

import org.json.JSONArray;
import org.json.JSONObject;

public class ProfileFragment extends Fragment {

    private TextView summaryView;
    private TextView dimensionsView;
    private TextView weakView;
    private TextView serverView;
    private Button refreshButton;
    private View root;

    @Nullable
    @Override
    public View onCreateView(
            @NonNull LayoutInflater inflater,
            @Nullable ViewGroup container,
            @Nullable Bundle savedInstanceState) {

        View view = inflater.inflate(R.layout.fragment_profile, container, false);
        root = view;

        summaryView = view.findViewById(R.id.text_stats_summary);
        dimensionsView = view.findViewById(R.id.text_stats_dimensions);
        weakView = view.findViewById(R.id.text_stats_weak);
        serverView = view.findViewById(R.id.text_server_info);
        refreshButton = view.findViewById(R.id.button_refresh_stats);

        refreshButton.setOnClickListener(v -> loadStats());
        view.findViewById(R.id.button_edit_server)
                .setOnClickListener(v -> showServerDialog());

        serverView.setText("服务器：" + Prefs.baseUrl(requireContext())
                + "\n口令：" + mask(Prefs.token(requireContext()))
                + "\n当前岗位：" + (Prefs.jobId(requireContext()) > 0
                ? Prefs.jobTitle(requireContext()) : "未选择"));

        return view;
    }

    @Override
    public void onResume() {
        super.onResume();
        loadStats();
    }

    private void showServerDialog() {
        android.widget.LinearLayout container = new android.widget.LinearLayout(requireContext());
        container.setOrientation(android.widget.LinearLayout.VERTICAL);
        int pad = (int) (16 * getResources().getDisplayMetrics().density);
        container.setPadding(pad, pad / 2, pad, 0);

        android.widget.EditText urlInput = new android.widget.EditText(requireContext());
        urlInput.setHint("http://111.228.5.142/offerpilot/api/v1");
        urlInput.setText(Prefs.baseUrl(requireContext()));
        container.addView(urlInput);

        android.widget.EditText tokenInput = new android.widget.EditText(requireContext());
        tokenInput.setHint("访问口令");
        tokenInput.setText(Prefs.token(requireContext()));
        container.addView(tokenInput);

        new android.app.AlertDialog.Builder(requireContext())
                .setTitle("服务器设置")
                .setView(container)
                .setNegativeButton("取消", null)
                .setPositiveButton("保存", (dialog, which) -> {
                    String url = urlInput.getText().toString().trim();
                    String token = tokenInput.getText().toString().trim();
                    if (url.isEmpty() || token.isEmpty()) {
                        Toast.makeText(requireContext(), "地址和口令都不能为空",
                                Toast.LENGTH_SHORT).show();
                        return;
                    }
                    Prefs.saveServer(requireContext(), url, token);
                    serverView.setText("服务器：" + Prefs.baseUrl(requireContext())
                            + "\n口令：" + mask(Prefs.token(requireContext()))
                            + "\n当前岗位：" + (Prefs.jobId(requireContext()) > 0
                            ? Prefs.jobTitle(requireContext()) : "未选择"));
                    loadStats();
                })
                .show();
    }

    private void loadStats() {
        refreshButton.setEnabled(false);
        refreshButton.setText("刷新中…");

        ApiClient.async(
                () -> ApiClient.getObject(requireContext(), "/stats"),
                new ApiClient.Callback<JSONObject>() {
                    @Override
                    public void onSuccess(JSONObject stats) {
                        if (!isAdded() || getView() != root) {
                            return;
                        }
                        refreshButton.setEnabled(true);
                        refreshButton.setText("刷新统计");

                        int sessions = stats.optInt("sessions", 0);
                        int finished = stats.optInt("finished", 0);
                        double avg = stats.optDouble("avg_score", 0);

                        summaryView.setText("练习 " + sessions + " 次，完成 " + finished
                                + " 次，平均分 " + String.format("%.1f", avg));

                        JSONObject dims = stats.optJSONObject("dimensions");
                        if (dims != null) {
                            dimensionsView.setText(String.format(
                                    "准确 %.1f   完整 %.1f   表达 %.1f",
                                    dims.optDouble("accuracy", 0),
                                    dims.optDouble("completeness", 0),
                                    dims.optDouble("expression", 0)));
                        }

                        JSONArray tags = stats.optJSONArray("weak_tags");
                        if (tags == null || tags.length() == 0) {
                            weakView.setText("薄弱点：还没有足够的数据");
                        } else {
                            StringBuilder builder = new StringBuilder("薄弱点：");
                            for (int i = 0; i < tags.length() && i < 5; i++) {
                                JSONObject tag = tags.optJSONObject(i);
                                if (tag == null) {
                                    continue;
                                }
                                if (i > 0) {
                                    builder.append("、");
                                }
                                builder.append(tag.optString("tag", "未分类"))
                                        .append("（").append(tag.optInt("count", 0)).append(" 次）");
                            }
                            weakView.setText(builder.toString());
                        }

                        serverView.setTextColor(Color.rgb(90, 90, 90));
                    }

                    @Override
                    public void onError(String message) {
                        if (!isAdded()) {
                            return;
                        }
                        refreshButton.setEnabled(true);
                        refreshButton.setText("刷新统计");
                        summaryView.setText("统计加载失败");
                        dimensionsView.setText(message);
                    }
                }
        );
    }

    private static String mask(String token) {
        if (token == null || token.length() <= 4) {
            return "未设置";
        }
        StringBuilder builder = new StringBuilder();
        for (int i = 0; i < token.length(); i++) {
            builder.append(i < 2 || i >= token.length() - 2 ? token.charAt(i) : '*');
        }
        return builder.toString();
    }
}
