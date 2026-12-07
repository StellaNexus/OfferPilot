package com.offerpilot.app;

import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.fragment.app.Fragment;

import org.json.JSONArray;
import org.json.JSONObject;

public class SummaryFragment extends Fragment {

    private static final String ARG_REPORT = "report_json";
    private static final String ARG_MODE = "mode";
    private static final String ARG_JOB = "job_title";

    public static SummaryFragment from(String reportJson, String mode, String jobTitle) {
        SummaryFragment fragment = new SummaryFragment();
        Bundle args = new Bundle();
        args.putString(ARG_REPORT, reportJson);
        args.putString(ARG_MODE, mode);
        args.putString(ARG_JOB, jobTitle);
        fragment.setArguments(args);
        return fragment;
    }

    @Nullable
    @Override
    public View onCreateView(
            @NonNull LayoutInflater inflater,
            @Nullable ViewGroup container,
            @Nullable Bundle savedInstanceState) {

        View view = inflater.inflate(R.layout.fragment_summary, container, false);

        TextView title = view.findViewById(R.id.text_summary_title);
        TextView score = view.findViewById(R.id.text_summary_score);
        TextView accuracy = view.findViewById(R.id.text_accuracy_score);
        TextView completeness = view.findViewById(R.id.text_completeness_score);
        TextView expression = view.findViewById(R.id.text_expression_score);
        TextView weak = view.findViewById(R.id.text_summary_weak_point);
        TextView strengths = view.findViewById(R.id.text_summary_strengths);
        TextView improvements = view.findViewById(R.id.text_summary_improvements);
        TextView advice = view.findViewById(R.id.text_summary_advice);
        Button back = view.findViewById(R.id.button_back_to_practice);

        Bundle args = getArguments();
        String json = args == null ? null : args.getString(ARG_REPORT);
        String mode = args == null ? "quick" : args.getString(ARG_MODE, "quick");
        String jobTitle = args == null ? "" : args.getString(ARG_JOB, "");

        title.setText("本轮练习完成"
                + (jobTitle == null || jobTitle.isEmpty() ? "" : " · " + jobTitle));

        back.setOnClickListener(v -> {
            if (getActivity() instanceof MainActivity) {
                ((MainActivity) getActivity()).closeOverlay();
            }
        });

        if (json == null || json.trim().isEmpty()) {
            score.setText("总结数据缺失");
            return view;
        }

        try {
            JSONObject report = new JSONObject(json);
            double overall = report.optDouble("overall", 0);
            score.setText(String.format("综合得分 %.1f / 10", overall));

            JSONObject dims = report.optJSONObject("dimensions");
            if (dims != null) {
                accuracy.setText(String.format("准确性：%.1f", dims.optDouble("accuracy", 0)));
                completeness.setText(String.format("完整性：%.1f",
                        dims.optDouble("completeness", 0)));
                expression.setText(String.format("表达：%.1f", dims.optDouble("expression", 0)));
            }

            String weakTags = join(report.optJSONArray("weak_tags"));
            weak.setText(weakTags.isEmpty() ? "主要薄弱点：暂无" : "主要薄弱点：" + weakTags);

            String strengthText = join(report.optJSONArray("strengths"));
            strengths.setText("做得好的地方\n"
                    + (strengthText.isEmpty() ? "暂无" : strengthText));
            strengths.setVisibility(View.VISIBLE);

            String improvementText = join(report.optJSONArray("improvements"));
            improvements.setText("需要改进\n"
                    + (improvementText.isEmpty() ? "暂无" : improvementText));
            improvements.setVisibility(View.VISIBLE);

            String adviceText = report.optString("advice", "");
            String nextSteps = join(report.optJSONArray("next_steps"));
            StringBuilder adviceBuilder = new StringBuilder("下一步");
            if (!nextSteps.isEmpty()) {
                adviceBuilder.append("\n").append(nextSteps);
            }
            if (!adviceText.isEmpty()) {
                adviceBuilder.append("\n\n").append(adviceText);
            }
            advice.setText(adviceBuilder.toString());
            advice.setVisibility(View.VISIBLE);
        } catch (Exception error) {
            score.setText("总结解析失败");
        }

        return view;
    }

    private static String join(JSONArray array) {
        if (array == null || array.length() == 0) {
            return "";
        }
        StringBuilder builder = new StringBuilder();
        for (int i = 0; i < array.length(); i++) {
            String item = array.optString(i, "");
            if (item.isEmpty()) {
                continue;
            }
            if (builder.length() > 0) {
                builder.append("\n");
            }
            builder.append("· ").append(item);
        }
        return builder.toString();
    }
}
