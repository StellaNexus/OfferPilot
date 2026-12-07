package com.offerpilot.app;

import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.fragment.app.Fragment;

import org.json.JSONArray;
import org.json.JSONObject;

public class JobListFragment extends Fragment {

    private LinearLayout listContainer;
    private TextView emptyView;
    private TextView statusView;

    @Nullable
    @Override
    public View onCreateView(
            @NonNull LayoutInflater inflater,
            @Nullable ViewGroup container,
            @Nullable Bundle savedInstanceState) {

        View view = inflater.inflate(R.layout.fragment_job_list, container, false);

        listContainer = view.findViewById(R.id.job_list_container);
        emptyView = view.findViewById(R.id.text_empty_jobs);
        statusView = view.findViewById(R.id.text_job_status);

        view.findViewById(R.id.button_add_job).setOnClickListener(v ->
                ((MainActivity) requireActivity()).openOverlay(new AddJobFragment()));

        return view;
    }

    @Override
    public void onResume() {
        super.onResume();
        loadJobs();
    }

    private void loadJobs() {
        if (statusView != null) {
            statusView.setText("正在加载岗位…");
        }

        ApiClient.async(
                () -> ApiClient.getArray(requireContext(), "/jobs"),
                new ApiClient.Callback<JSONArray>() {
                    @Override
                    public void onSuccess(JSONArray jobs) {
                        if (!isAdded() || getView() == null) {
                            return;
                        }
                        render(jobs);
                    }

                    @Override
                    public void onError(String message) {
                        if (!isAdded() || statusView == null) {
                            return;
                        }
                        statusView.setText(message);
                        listContainer.removeAllViews();
                        emptyView.setVisibility(View.GONE);
                    }
                }
        );
    }

    private void render(JSONArray jobs) {
        listContainer.removeAllViews();
        statusView.setText(jobs.length() == 0 ? "" : "长按可删除岗位");

        boolean empty = jobs.length() == 0;
        emptyView.setVisibility(empty ? View.VISIBLE : View.GONE);

        long selectedId = Prefs.jobId(requireContext());

        for (int i = 0; i < jobs.length(); i++) {
            JSONObject job = jobs.optJSONObject(i);
            if (job == null) {
                continue;
            }
            listContainer.addView(createRow(job, job.optLong("id", -1L) == selectedId));
        }
    }

    private View createRow(JSONObject job, boolean selected) {
        long id = job.optLong("id", -1L);
        String title = job.optString("title", "未命名岗位");
        String company = job.optString("company", "");
        String description = job.optString("description", "");

        LinearLayout row = new LinearLayout(requireContext());
        row.setOrientation(LinearLayout.VERTICAL);
        row.setPadding(dp(16), dp(14), dp(16), dp(14));
        row.setBackgroundColor(selected ? Color.rgb(235, 243, 255) : Color.WHITE);

        TextView titleView = new TextView(requireContext());
        titleView.setText(title + (selected ? "  ·  已选中" : ""));
        titleView.setTextSize(17);
        titleView.setTextColor(Color.rgb(25, 25, 25));
        titleView.setTypeface(null, android.graphics.Typeface.BOLD);

        TextView companyView = new TextView(requireContext());
        companyView.setText(company.isEmpty() ? "点击开始练习" : company);
        companyView.setTextSize(13);
        companyView.setTextColor(Color.rgb(120, 120, 120));
        companyView.setPadding(0, dp(4), 0, 0);

        TextView descView = new TextView(requireContext());
        String preview = description.replace('\n', ' ').trim();
        if (preview.length() > 70) {
            preview = preview.substring(0, 70) + "…";
        }
        descView.setText(preview);
        descView.setTextSize(13);
        descView.setTextColor(Color.rgb(90, 90, 90));
        descView.setPadding(0, dp(6), 0, 0);

        row.addView(titleView);
        row.addView(companyView);
        row.addView(descView);

        row.setOnClickListener(v -> {
            Prefs.selectJob(requireContext(), id, title, company);
            if (getActivity() instanceof MainActivity) {
                ((MainActivity) getActivity()).selectTab(1);
            }
        });

        row.setOnLongClickListener(v -> {
            new android.app.AlertDialog.Builder(requireContext())
                    .setTitle("删除岗位")
                    .setMessage("确定删除「" + title + "」吗？")
                    .setNegativeButton("取消", null)
                    .setPositiveButton("删除", (dialog, which) -> deleteJob(id))
                    .show();
            return true;
        });

        return row;
    }

    private void deleteJob(long id) {
        ApiClient.async(
                () -> {
                    ApiClient.delete(requireContext(), "/jobs/" + id);
                    return Boolean.TRUE;
                },
                new ApiClient.Callback<Boolean>() {
                    @Override
                    public void onSuccess(Boolean value) {
                        if (!isAdded()) {
                            return;
                        }
                        if (Prefs.jobId(requireContext()) == id) {
                            Prefs.clearJob(requireContext());
                        }
                        loadJobs();
                    }

                    @Override
                    public void onError(String message) {
                        if (isAdded()) {
                            android.widget.Toast.makeText(requireContext(), message,
                                    android.widget.Toast.LENGTH_LONG).show();
                        }
                    }
                }
        );
    }

    private int dp(int value) {
        return (int) (value * getResources().getDisplayMetrics().density + 0.5f);
    }
}
