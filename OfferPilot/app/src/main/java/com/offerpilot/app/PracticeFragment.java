package com.offerpilot.app;

import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.drawerlayout.widget.DrawerLayout;
import androidx.fragment.app.Fragment;

import org.json.JSONArray;
import org.json.JSONObject;

public class PracticeFragment extends Fragment {

    private String currentMode = "quick";
    private DrawerLayout drawer;
    private TextView jobChip;
    private EditText chatInput;
    private Button sendButton;

    private final int selectedColor = Color.rgb(210, 225, 250);

    @Nullable
    @Override
    public View onCreateView(
            @NonNull LayoutInflater inflater,
            @Nullable ViewGroup container,
            @Nullable Bundle savedInstanceState) {

        View view = inflater.inflate(R.layout.fragment_practice, container, false);

        drawer = view.findViewById(R.id.practice_drawer);
        jobChip = view.findViewById(R.id.text_selected_job);
        chatInput = view.findViewById(R.id.edit_chat_input);
        sendButton = view.findViewById(R.id.button_send_message);

        TextView quickCard = view.findViewById(R.id.card_quick_practice);
        TextView standardCard = view.findViewById(R.id.card_standard_practice);
        TextView fullCard = view.findViewById(R.id.card_full_mock_interview);

        quickCard.setOnClickListener(v -> {
            currentMode = "quick";
            updateModeSelection(quickCard, standardCard, fullCard);
        });
        standardCard.setOnClickListener(v -> {
            currentMode = "standard";
            updateModeSelection(quickCard, standardCard, fullCard);
        });
        fullCard.setOnClickListener(v -> {
            currentMode = "full_interview";
            updateModeSelection(quickCard, standardCard, fullCard);
        });
        updateModeSelection(quickCard, standardCard, fullCard);

        chatInput.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
            }

            @Override
            public void afterTextChanged(Editable s) {
                sendButton.setBackgroundTintList(
                        ColorStateList.valueOf(Color.rgb(33, 150, 243)));
            }
        });

        sendButton.setOnClickListener(v -> startPractice());

        view.findViewById(R.id.button_history).setOnClickListener(v -> {
            loadHistory(view);
            drawer.openDrawer(Gravity.LEFT);
        });
        view.findViewById(R.id.button_close_history).setOnClickListener(v ->
                drawer.closeDrawer(Gravity.LEFT));
        view.findViewById(R.id.button_new_practice).setOnClickListener(v -> {
            chatInput.setText("");
            currentMode = "quick";
            updateModeSelection(quickCard, standardCard, fullCard);
            drawer.closeDrawer(Gravity.LEFT);
        });

        return view;
    }

    @Override
    public void onResume() {
        super.onResume();
        updateJobChip();
    }

    private void updateJobChip() {
        if (jobChip == null) {
            return;
        }
        long jobId = Prefs.jobId(requireContext());
        if (jobId <= 0) {
            jobChip.setText("当前岗位：未选择（去「岗位」页挑一个）");
            jobChip.setTextColor(Color.rgb(200, 70, 70));
        } else {
            String title = Prefs.jobTitle(requireContext());
            String company = Prefs.jobCompany(requireContext());
            jobChip.setText("当前岗位：" + title + (company.isEmpty() ? "" : " · " + company));
            jobChip.setTextColor(Color.rgb(53, 105, 212));
        }
    }

    private void startPractice() {
        long jobId = Prefs.jobId(requireContext());
        if (jobId <= 0) {
            Toast.makeText(requireContext(), "先到「岗位」页添加并选中一个岗位", Toast.LENGTH_LONG).show();
            if (getActivity() instanceof MainActivity) {
                ((MainActivity) getActivity()).selectTab(0);
            }
            return;
        }

        JSONObject body = new JSONObject();
        try {
            body.put("mode", currentMode);
            body.put("job_id", jobId);
        } catch (Exception ignored) {
            // 不会发生
        }

        sendButton.setEnabled(false);
        sendButton.setText("出题中…");

        ApiClient.async(
                () -> ApiClient.postObject(requireContext(), "/practice/sessions", body),
                new ApiClient.Callback<JSONObject>() {
                    @Override
                    public void onSuccess(JSONObject session) {
                        if (!isAdded()) {
                            return;
                        }
                        sendButton.setEnabled(true);
                        sendButton.setText("开始练习");
                        chatInput.setText("");

                        String json = session.toString();
                        if (getActivity() instanceof MainActivity) {
                            ((MainActivity) getActivity())
                                    .openOverlay(QuestionFragment.start(json));
                        }
                    }

                    @Override
                    public void onError(String message) {
                        if (!isAdded()) {
                            return;
                        }
                        sendButton.setEnabled(true);
                        sendButton.setText("开始练习");
                        Toast.makeText(requireContext(), message, Toast.LENGTH_LONG).show();
                    }
                }
        );
    }

    // ------------------------------------------------------------ 历史练习

    private void loadHistory(View view) {
        LinearLayout historyList = view.findViewById(R.id.history_list_container);
        TextView emptyHistory = view.findViewById(R.id.text_empty_history);

        historyList.removeAllViews();
        emptyHistory.setText("加载中…");
        emptyHistory.setVisibility(View.VISIBLE);

        ApiClient.async(
                () -> ApiClient.getArray(requireContext(), "/practice/sessions"),
                new ApiClient.Callback<JSONArray>() {
                    @Override
                    public void onSuccess(JSONArray sessions) {
                        if (!isAdded() || getView() != view) {
                            return;
                        }
                        historyList.removeAllViews();
                        emptyHistory.setVisibility(sessions.length() == 0
                                ? View.VISIBLE : View.GONE);
                        emptyHistory.setText("暂无历史练习");

                        for (int i = 0; i < sessions.length(); i++) {
                            JSONObject session = sessions.optJSONObject(i);
                            if (session != null) {
                                historyList.addView(createHistoryItem(session));
                            }
                        }
                    }

                    @Override
                    public void onError(String message) {
                        if (!isAdded()) {
                            return;
                        }
                        emptyHistory.setText(message);
                        emptyHistory.setVisibility(View.VISIBLE);
                    }
                }
        );
    }

    private View createHistoryItem(JSONObject session) {
        long id = session.optLong("id", -1L);
        String mode = session.optString("mode", "quick");
        String status = session.optString("status", "");
        String jobTitle = session.optString("job_title", "");
        double avg = session.optDouble("avg_score", -1);

        LinearLayout row = new LinearLayout(requireContext());
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(12), dp(8), dp(8), dp(8));

        LinearLayout texts = new LinearLayout(requireContext());
        texts.setOrientation(LinearLayout.VERTICAL);
        texts.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1));

        TextView main = new TextView(requireContext());
        main.setText(modeLabel(mode) + " · " + ("FINISHED".equals(status) ? "已完成" : "进行中"));
        main.setTextSize(16);
        main.setTextColor(Color.rgb(40, 40, 40));

        TextView sub = new TextView(requireContext());
        String scoreText = avg >= 0 ? String.format("均分 %.1f", avg) : "未评分";
        sub.setText((jobTitle.isEmpty() ? "未关联岗位" : jobTitle) + " · " + scoreText);
        sub.setTextSize(12);
        sub.setTextColor(Color.rgb(130, 130, 130));

        texts.addView(main);
        texts.addView(sub);

        ImageButton deleteButton = new ImageButton(requireContext());
        deleteButton.setLayoutParams(new LinearLayout.LayoutParams(dp(44), dp(44)));
        deleteButton.setImageResource(R.drawable.ic_delete);
        deleteButton.setBackgroundResource(android.R.drawable.list_selector_background);
        deleteButton.setContentDescription("删除练习");

        row.addView(texts);
        row.addView(deleteButton);

        row.setOnClickListener(v -> openReplay(id));
        deleteButton.setOnClickListener(v -> new android.app.AlertDialog.Builder(requireContext())
                .setTitle("删除练习")
                .setMessage("确定要删除这条练习记录吗？")
                .setNegativeButton("取消", null)
                .setPositiveButton("删除", (dialog, which) -> deleteSession(id))
                .show());

        return row;
    }

    private void openReplay(long id) {
        ApiClient.async(
                () -> ApiClient.getObject(requireContext(), "/practice/sessions/" + id),
                new ApiClient.Callback<JSONObject>() {
                    @Override
                    public void onSuccess(JSONObject session) {
                        if (!isAdded()) {
                            return;
                        }
                        drawer.closeDrawer(Gravity.LEFT);
                        if (getActivity() instanceof MainActivity) {
                            ((MainActivity) getActivity())
                                    .openOverlay(QuestionFragment.replay(session.toString()));
                        }
                    }

                    @Override
                    public void onError(String message) {
                        if (isAdded()) {
                            Toast.makeText(requireContext(), message, Toast.LENGTH_LONG).show();
                        }
                    }
                }
        );
    }

    private void deleteSession(long id) {
        ApiClient.async(
                () -> {
                    ApiClient.delete(requireContext(), "/practice/sessions/" + id);
                    return Boolean.TRUE;
                },
                new ApiClient.Callback<Boolean>() {
                    @Override
                    public void onSuccess(Boolean value) {
                        if (isAdded() && getView() != null) {
                            loadHistory(getView());
                        }
                    }

                    @Override
                    public void onError(String message) {
                        if (isAdded()) {
                            Toast.makeText(requireContext(), message, Toast.LENGTH_LONG).show();
                        }
                    }
                }
        );
    }

    // ------------------------------------------------------------ 样式

    private static String modeLabel(String mode) {
        if ("quick".equals(mode)) {
            return "快速练习";
        }
        if ("standard".equals(mode)) {
            return "标准练习";
        }
        return "完整面试";
    }

    private void updateModeSelection(TextView quick, TextView standard, TextView full) {
        updateCardStyle(quick, "quick".equals(currentMode));
        updateCardStyle(standard, "standard".equals(currentMode));
        updateCardStyle(full, "full_interview".equals(currentMode));
    }

    private void updateCardStyle(TextView card, boolean selected) {
        GradientDrawable background = new GradientDrawable();
        background.setColor(selected ? selectedColor : Color.TRANSPARENT);
        background.setCornerRadius(selected ? 32 : 0);
        card.setBackground(background);
        card.setTextColor(selected ? Color.rgb(53, 105, 212) : Color.rgb(40, 40, 40));
        card.setTypeface(null, selected
                ? android.graphics.Typeface.BOLD
                : android.graphics.Typeface.NORMAL);
    }

    private int dp(int value) {
        return (int) (value * getResources().getDisplayMetrics().density + 0.5f);
    }
}
