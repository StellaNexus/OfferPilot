package com.offerpilot.app;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.drawerlayout.widget.DrawerLayout;
import androidx.fragment.app.Fragment;

import org.json.JSONArray;
import org.json.JSONObject;

public class QuestionFragment extends Fragment {

    private static final String ARG_SESSION_JSON = "session_json";
    private static final String ARG_REPLAY = "replay";

    public static QuestionFragment start(String sessionJson) {
        QuestionFragment fragment = new QuestionFragment();
        Bundle args = new Bundle();
        args.putString(ARG_SESSION_JSON, sessionJson);
        args.putBoolean(ARG_REPLAY, false);
        fragment.setArguments(args);
        return fragment;
    }

    public static QuestionFragment replay(String sessionJson) {
        QuestionFragment fragment = new QuestionFragment();
        Bundle args = new Bundle();
        args.putString(ARG_SESSION_JSON, sessionJson);
        args.putBoolean(ARG_REPLAY, true);
        fragment.setArguments(args);
        return fragment;
    }

    private JSONObject session;
    private JSONArray questions = new JSONArray();
    private long sessionId = -1L;
    private String mode = "quick";
    private String jobTitle = "";
    private int currentIndex = 1;
    private int total = 0;
    private boolean replay = false;
    private boolean busy = false;
    private boolean finished = false;

    private LinearLayout chatContainer;
    private ScrollView scrollChat;
    private TextView progressView;
    private TextView questionView;
    private EditText input;
    private Button sendButton;
    private DrawerLayout drawer;
    private View typingBubble;

    @Nullable
    @Override
    public View onCreateView(
            @NonNull LayoutInflater inflater,
            @Nullable ViewGroup container,
            @Nullable Bundle savedInstanceState) {

        View view = inflater.inflate(R.layout.fragment_question, container, false);

        chatContainer = view.findViewById(R.id.chat_container);
        scrollChat = view.findViewById(R.id.scroll_chat);
        progressView = view.findViewById(R.id.text_question_progress);
        questionView = view.findViewById(R.id.text_question_content);
        input = view.findViewById(R.id.edit_chat_input);
        sendButton = view.findViewById(R.id.button_question_send);
        drawer = view.findViewById(R.id.practice_drawer);

        view.findViewById(R.id.button_history).setOnClickListener(v -> {
            loadHistory(view);
            drawer.openDrawer(Gravity.LEFT);
        });
        view.findViewById(R.id.button_close_history).setOnClickListener(v ->
                drawer.closeDrawer(Gravity.LEFT));

        // 「新建练习」= 关掉抽屉并退回练习页，重新选模式开始
        view.findViewById(R.id.button_new_practice).setOnClickListener(v -> {
            drawer.closeDrawer(Gravity.LEFT);
            if (getActivity() instanceof MainActivity) {
                ((MainActivity) getActivity()).closeOverlay();
            }
        });

        scrollChat.setOnTouchListener((v, event) -> {
            hideKeyboard();
            return false;
        });

        input.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
            }

            @Override
            public void afterTextChanged(Editable s) {
                boolean hasText = s.toString().trim().length() > 0;
                sendButton.setEnabled(hasText && !busy && !finished);
                sendButton.setBackgroundTintList(ColorStateList.valueOf(hasText
                        ? Color.rgb(33, 150, 243)
                        : Color.rgb(189, 189, 189)));
            }
        });

        sendButton.setOnClickListener(v -> submitAnswer());

        // 布局里的示例气泡只是占位，进来先清空，避免和真实对话混在一起
        chatContainer.removeAllViews();
        questionView.setText("");

        Bundle args = getArguments();
        replay = args != null && args.getBoolean(ARG_REPLAY, false);
        String json = args == null ? null : args.getString(ARG_SESSION_JSON);

        if (json == null || json.trim().isEmpty()) {
            progressView.setText("练习");
            renderAi("没有拿到练习数据，请返回重新开始。");
            lockInput("请返回重新开始");
            return view;
        }

        try {
            session = new JSONObject(json);
        } catch (Exception error) {
            session = null;
        }

        if (session == null) {
            progressView.setText("练习");
            renderAi("练习数据解析失败，请返回重新开始。");
            lockInput("请返回重新开始");
            return view;
        }

        sessionId = session.optLong("id", -1L);
        mode = session.optString("mode", "quick");
        jobTitle = session.optString("job_title", "");
        JSONArray raw = session.optJSONArray("questions");
        if (raw != null) {
            questions = raw;
        }
        total = session.optInt("total", questions.length());
        currentIndex = session.optInt("current_index", 1);
        if (currentIndex < 1) {
            currentIndex = 1;
        }

        if (replay) {
            updateProgress();
            loadTurns();
            lockInput("历史回放，仅供查看");
        } else {
            updateProgress();
            if (questions.length() == 0) {
                renderAi("题目生成失败，请返回重新开始。");
                lockInput("请返回重新开始");
            } else {
                renderAi("你好，我是 OfferPilot 面试官。下面针对「"
                        + (jobTitle.isEmpty() ? "目标岗位" : jobTitle)
                        + "」开始出题。");
                renderAi(questionText(currentIndex));
            }
        }

        return view;
    }

    // ------------------------------------------------------------ 交互

    private void submitAnswer() {
        if (busy || finished || replay) {
            return;
        }
        final String text = input.getText().toString().trim();
        if (text.isEmpty()) {
            return;
        }

        addBubble(text, true);
        input.setText("");
        hideKeyboard();
        busy = true;
        sendButton.setEnabled(false);
        showTyping("面试官正在阅读你的回答…");

        JSONObject body = new JSONObject();
        try {
            body.put("content", text);
        } catch (Exception ignored) {
            // 不会发生
        }

        final boolean[] settled = {false};

        ApiClient.streamJson(requireContext(),
                "/practice/sessions/" + sessionId + "/answer/stream", body,
                new ApiClient.StreamListener() {
                    @Override
                    public void onStage(String message) {
                        if (!isAdded() || settled[0]) {
                            return;
                        }
                        setTypingText(message.isEmpty() ? "思考中…" : message + "…");
                    }

                    @Override
                    public void onPartial(String field, String value) {
                        if (!isAdded() || settled[0]) {
                            return;
                        }
                        if ("reference_answer".equals(field)) {
                            // 参考答案是模型最先写出的字段，边生成边显示
                            setTypingText("参考答案草稿（生成中）\n" + value);
                        }
                    }

                    @Override
                    public void onResult(JSONObject data) {
                        if (!isAdded() || settled[0]) {
                            return;
                        }
                        settled[0] = true;
                        hideTyping();
                        busy = false;
                        handleAnswer(data);
                    }

                    @Override
                    public void onError(String message) {
                        if (!isAdded() || settled[0]) {
                            return;
                        }
                        settled[0] = true;
                        // 流式通道不通（网络/代理不支持 SSE）时退回一次性接口
                        hideTyping();
                        fallbackAnswer(text);
                    }
                });
    }

    /** 流式失败时的兜底：还是走原来的 /answer，保证结果不丢。 */
    private void fallbackAnswer(String text) {
        showTyping("换个通道再试一次…");

        JSONObject body = new JSONObject();
        try {
            body.put("content", text);
        } catch (Exception ignored) {
            // 不会发生
        }

        ApiClient.async(
                () -> ApiClient.postObject(requireContext(),
                        "/practice/sessions/" + sessionId + "/answer", body),
                new ApiClient.Callback<JSONObject>() {
                    @Override
                    public void onSuccess(JSONObject answer) {
                        if (!isAdded()) {
                            return;
                        }
                        hideTyping();
                        busy = false;
                        handleAnswer(answer);
                    }

                    @Override
                    public void onError(String message) {
                        if (!isAdded()) {
                            return;
                        }
                        hideTyping();
                        busy = false;
                        sendButton.setEnabled(true);
                        addBubble("请求失败：" + message, false);
                        scrollToBottom();
                    }
                }
        );
    }

    private void handleAnswer(JSONObject answer) {
        JSONObject scores = answer.optJSONObject("scores");
        double overall = scores == null ? 0 : scores.optDouble("overall", 0);
        int accuracy = scores == null ? 0 : scores.optInt("accuracy", 0);
        int completeness = scores == null ? 0 : scores.optInt("completeness", 0);
        int expression = scores == null ? 0 : scores.optInt("expression", 0);

        StringBuilder feedback = new StringBuilder();
        feedback.append("评分 ")
                .append(String.format("%.1f", overall))
                .append(" / 10（准确 ")
                .append(accuracy)
                .append(" · 完整 ")
                .append(completeness)
                .append(" · 表达 ")
                .append(expression)
                .append("）");

        String issue = answer.optString("core_issue", "");
        if (!issue.isEmpty()) {
            feedback.append("\n\n核心问题：").append(issue);
        }
        String improvement = answer.optString("improvement", "");
        if (!improvement.isEmpty()) {
            feedback.append("\n\n怎么改：").append(improvement);
        }
        String reference = answer.optString("reference_answer", "");
        if (!reference.isEmpty()) {
            feedback.append("\n\n参考答案：").append(reference);
        }
        addBubble(feedback.toString(), false);

        total = answer.optInt("total", total);
        int answeredIndex = answer.optInt("question_idx", currentIndex);
        String next = answer.optString("next_action", "next_question");

        if ("finish".equals(next)) {
            finished = true;
            updateProgress();
            renderAi("本轮练习完成，正在生成总结…");
            lockInput("本轮已结束");
            finishSession();
            return;
        }

        if ("next_question".equals(next)) {
            currentIndex = answeredIndex + 1;
            if (currentIndex > total) {
                finished = true;
                updateProgress();
                renderAi("题目已答完，正在生成总结…");
                lockInput("本轮已结束");
                finishSession();
                return;
            }
            updateProgress();
            renderAi(questionText(currentIndex));
        } else {
            updateProgress();
            String followUp = answer.optString("follow_up", "");
            renderAi(followUp.isEmpty() ? "能再展开讲讲吗？" : followUp);
        }

        sendButton.setEnabled(false);
        sendButton.setText("发送");
    }

    private void finishSession() {
        ApiClient.async(
                () -> ApiClient.postObject(requireContext(),
                        "/practice/sessions/" + sessionId + "/finish", new JSONObject()),
                new ApiClient.Callback<JSONObject>() {
                    @Override
                    public void onSuccess(JSONObject report) {
                        if (!isAdded()) {
                            return;
                        }
                        if (getActivity() instanceof MainActivity) {
                            ((MainActivity) getActivity())
                                    .openOverlay(SummaryFragment.from(report.toString(), mode,
                                            jobTitle));
                        }
                    }

                    @Override
                    public void onError(String message) {
                        if (isAdded()) {
                            addBubble("总结生成失败：" + message, false);
                            scrollToBottom();
                        }
                    }
                }
        );
    }

    // ------------------------------------------------------------ 回放

    private void loadTurns() {
        ApiClient.async(
                () -> ApiClient.getArray(requireContext(),
                        "/practice/sessions/" + sessionId + "/turns"),
                new ApiClient.Callback<JSONArray>() {
                    @Override
                    public void onSuccess(JSONArray turns) {
                        if (!isAdded()) {
                            return;
                        }
                        if (turns.length() == 0) {
                            renderAi("这条练习还没有作答记录。");
                            return;
                        }
                        for (int i = 0; i < turns.length(); i++) {
                            JSONObject turn = turns.optJSONObject(i);
                            if (turn == null) {
                                continue;
                            }
                            String question = turn.optString("question", "");
                            if (!question.isEmpty()) {
                                renderAi(question);
                            }
                            String content = turn.optString("content", "");
                            if (!content.isEmpty()) {
                                addBubble(content, true);
                            }
                            double overall = (turn.optDouble("accuracy", 0)
                                    + turn.optDouble("completeness", 0)
                                    + turn.optDouble("expression", 0)) / 3.0;
                            StringBuilder feedback = new StringBuilder();
                            feedback.append("评分 ").append(String.format("%.1f", overall))
                                    .append(" / 10");
                            String issue = turn.optString("core_issue", "");
                            if (!issue.isEmpty()) {
                                feedback.append("\n\n核心问题：").append(issue);
                            }
                            String improvement = turn.optString("improvement", "");
                            if (!improvement.isEmpty()) {
                                feedback.append("\n\n怎么改：").append(improvement);
                            }
                            addBubble(feedback.toString(), false);
                        }
                        scrollToBottom();
                    }

                    @Override
                    public void onError(String message) {
                        if (isAdded()) {
                            renderAi("回放加载失败：" + message);
                        }
                    }
                }
        );
    }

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
                        emptyHistory.setText("暂无历史练习");
                        emptyHistory.setVisibility(sessions.length() == 0
                                ? View.VISIBLE : View.GONE);

                        for (int i = 0; i < sessions.length(); i++) {
                            JSONObject item = sessions.optJSONObject(i);
                            if (item == null) {
                                continue;
                            }
                            long id = item.optLong("id", -1L);
                            String itemMode = item.optString("mode", "quick");
                            String status = item.optString("status", "");
                            double avg = item.optDouble("avg_score", -1);

                            LinearLayout row = new LinearLayout(requireContext());
                            row.setOrientation(LinearLayout.HORIZONTAL);
                            row.setGravity(Gravity.CENTER_VERTICAL);
                            row.setPadding(dp(12), dp(8), dp(8), dp(8));

                            TextView text = new TextView(requireContext());
                            text.setLayoutParams(new LinearLayout.LayoutParams(0,
                                    LinearLayout.LayoutParams.WRAP_CONTENT, 1));
                            String scoreText = avg >= 0
                                    ? String.format(" · 均分 %.1f", avg) : "";
                            text.setText(modeLabel(itemMode) + " · "
                                    + ("FINISHED".equals(status) ? "已完成" : "进行中") + scoreText);
                            text.setTextSize(15);
                            text.setTextColor(Color.rgb(40, 40, 40));

                            ImageButton deleteButton = new ImageButton(requireContext());
                            deleteButton.setLayoutParams(
                                    new LinearLayout.LayoutParams(dp(44), dp(44)));
                            deleteButton.setImageResource(R.drawable.ic_delete);
                            deleteButton.setBackgroundResource(
                                    android.R.drawable.list_selector_background);
                            deleteButton.setContentDescription("删除练习");

                            row.addView(text);
                            row.addView(deleteButton);

                            row.setOnClickListener(v -> {
                                drawer.closeDrawer(Gravity.LEFT);
                                openReplay(id);
                            });
                            deleteButton.setOnClickListener(v ->
                                    new android.app.AlertDialog.Builder(requireContext())
                                            .setTitle("删除练习")
                                            .setNegativeButton("取消", null)
                                            .setPositiveButton("删除", (dialog, which) ->
                                                    deleteSession(id, view))
                                            .show());

                            historyList.addView(row);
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

    private void openReplay(long id) {
        ApiClient.async(
                () -> ApiClient.getObject(requireContext(), "/practice/sessions/" + id),
                new ApiClient.Callback<JSONObject>() {
                    @Override
                    public void onSuccess(JSONObject data) {
                        if (!isAdded()) {
                            return;
                        }
                        if (getActivity() instanceof MainActivity) {
                            ((MainActivity) getActivity())
                                    .openOverlay(QuestionFragment.replay(data.toString()));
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

    private void deleteSession(long id, View view) {
        ApiClient.async(
                () -> {
                    ApiClient.delete(requireContext(), "/practice/sessions/" + id);
                    return Boolean.TRUE;
                },
                new ApiClient.Callback<Boolean>() {
                    @Override
                    public void onSuccess(Boolean value) {
                        if (isAdded() && getView() == view) {
                            loadHistory(view);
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

    // ------------------------------------------------------------ 渲染

    private String questionText(int index) {
        if (index >= 1 && index <= questions.length()) {
            JSONObject item = questions.optJSONObject(index - 1);
            if (item != null) {
                return "第 " + index + " 题：" + item.optString("content", "");
            }
        }
        return "第 " + index + " 题：请继续作答。";
    }

    private void updateProgress() {
        String label;
        if ("quick".equals(mode)) {
            label = "快速练习";
        } else if ("standard".equals(mode)) {
            label = "标准练习";
        } else {
            label = "完整面试";
        }
        if (replay) {
            progressView.setText(label + " · 历史回放");
        } else {
            int shown = Math.min(currentIndex, Math.max(total, 1));
            progressView.setText(label + " · " + shown + " / " + Math.max(total, 1));
        }
    }

    private void renderAi(String text) {
        addBubble(text, false);
    }

    private void addBubble(String text, boolean fromUser) {
        TextView bubble = new TextView(requireContext());
        bubble.setText(text);
        bubble.setTextSize(16);
        bubble.setTextColor(Color.rgb(30, 30, 30));
        bubble.setPadding(dp(14), dp(10), dp(14), dp(10));
        bubble.setBackgroundResource(fromUser
                ? R.drawable.bg_user_message
                : R.drawable.bg_ai_message);

        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT);
        params.gravity = fromUser ? Gravity.END : Gravity.START;
        params.topMargin = dp(10);
        params.setMarginStart(dp(20));
        params.setMarginEnd(dp(20));
        bubble.setLayoutParams(params);

        int maxWidth = (int) (getResources().getDisplayMetrics().widthPixels * 0.78f);
        bubble.setMaxWidth(maxWidth);

        chatContainer.addView(bubble);
        scrollToBottom();
    }

    private void showTyping(String initialText) {
        TextView bubble = new TextView(requireContext());
        bubble.setText(initialText);
        bubble.setTextSize(15);
        bubble.setTextColor(Color.rgb(120, 120, 120));
        bubble.setPadding(dp(14), dp(10), dp(14), dp(10));
        bubble.setBackgroundResource(R.drawable.bg_ai_message);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT);
        params.gravity = Gravity.START;
        params.topMargin = dp(10);
        params.setMarginStart(dp(20));
        bubble.setLayoutParams(params);
        typingBubble = bubble;
        chatContainer.addView(bubble);
        scrollToBottom();
    }

    /** 流式过程中不断刷新占位气泡的文字 */
    private void setTypingText(String text) {
        if (typingBubble instanceof TextView) {
            ((TextView) typingBubble).setText(text);
            scrollToBottom();
        }
    }

    private void hideTyping() {
        if (typingBubble != null) {
            chatContainer.removeView(typingBubble);
            typingBubble = null;
        }
    }

    private void scrollToBottom() {
        scrollChat.post(() -> scrollChat.fullScroll(View.FOCUS_DOWN));
    }

    private void lockInput(String hint) {
        input.setEnabled(false);
        sendButton.setEnabled(false);
        input.setHint(hint);
    }

    private void hideKeyboard() {
        input.clearFocus();
        InputMethodManager manager = (InputMethodManager)
                requireActivity().getSystemService(Context.INPUT_METHOD_SERVICE);
        if (manager != null) {
            manager.hideSoftInputFromWindow(input.getWindowToken(), 0);
        }
    }

    private static String modeLabel(String value) {
        if ("quick".equals(value)) {
            return "快速练习";
        }
        if ("standard".equals(value)) {
            return "标准练习";
        }
        return "完整面试";
    }

    private int dp(int value) {
        return (int) (value * getResources().getDisplayMetrics().density + 0.5f);
    }
}
