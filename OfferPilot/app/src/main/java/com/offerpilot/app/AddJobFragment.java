package com.offerpilot.app;

import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.fragment.app.Fragment;

import org.json.JSONObject;

public class AddJobFragment extends Fragment {

    private EditText titleInput;
    private EditText companyInput;
    private EditText descriptionInput;
    private Button saveButton;

    @Nullable
    @Override
    public View onCreateView(
            @NonNull LayoutInflater inflater,
            @Nullable ViewGroup container,
            @Nullable Bundle savedInstanceState) {

        View view = inflater.inflate(R.layout.fragment_add_job, container, false);

        titleInput = view.findViewById(R.id.edit_job_title);
        companyInput = view.findViewById(R.id.edit_job_company);
        descriptionInput = view.findViewById(R.id.edit_job_description);
        saveButton = view.findViewById(R.id.button_save_job);

        view.findViewById(R.id.button_cancel_job).setOnClickListener(v ->
                requireActivity().getSupportFragmentManager().popBackStack());

        saveButton.setOnClickListener(v -> save());
        return view;
    }

    private void save() {
        String title = titleInput.getText().toString().trim();
        String company = companyInput.getText().toString().trim();
        String description = descriptionInput.getText().toString().trim();

        if (title.isEmpty()) {
            Toast.makeText(requireContext(), "请填写岗位名称", Toast.LENGTH_SHORT).show();
            return;
        }
        if (company.isEmpty()) {
            company = "未知公司";
        }
        if (description.length() < 10) {
            Toast.makeText(requireContext(), "岗位描述太短，至少 10 个字", Toast.LENGTH_SHORT).show();
            return;
        }

        JSONObject body = new JSONObject();
        try {
            body.put("title", title);
            body.put("company", company);
            body.put("description", description);
        } catch (Exception ignored) {
            // JSONObject 只在极端情况下抛异常，这里不会发生
        }

        saveButton.setEnabled(false);
        saveButton.setText("保存中…");

        final String finalCompany = company;
        ApiClient.async(
                () -> ApiClient.postObject(requireContext(), "/jobs", body),
                new ApiClient.Callback<JSONObject>() {
                    @Override
                    public void onSuccess(JSONObject job) {
                        if (!isAdded()) {
                            return;
                        }
                        long id = job.optLong("id", -1L);
                        if (id > 0) {
                            Prefs.selectJob(requireContext(), id, title, finalCompany);
                        }
                        Toast.makeText(requireContext(), "岗位已保存", Toast.LENGTH_SHORT).show();
                        requireActivity().getSupportFragmentManager().popBackStack();
                    }

                    @Override
                    public void onError(String message) {
                        if (!isAdded()) {
                            return;
                        }
                        saveButton.setEnabled(true);
                        saveButton.setText("保存岗位");
                        Toast.makeText(requireContext(), message, Toast.LENGTH_LONG).show();
                    }
                }
        );
    }
}
