package com.offerpilot.app;

import android.content.Context;
import android.content.SharedPreferences;

/** 本地配置：服务器地址、访问口令、当前选中的岗位。 */
public final class Prefs {

    private static final String FILE = "offerpilot_settings";
    private static final String KEY_BASE_URL = "base_url";
    private static final String KEY_TOKEN = "token";
    private static final String KEY_JOB_ID = "job_id";
    private static final String KEY_JOB_TITLE = "job_title";
    private static final String KEY_JOB_COMPANY = "job_company";

    private Prefs() {
    }

    private static SharedPreferences store(Context context) {
        return context.getApplicationContext()
                .getSharedPreferences(FILE, Context.MODE_PRIVATE);
    }

    public static String baseUrl(Context context) {
        String value = store(context).getString(KEY_BASE_URL, ApiClient.DEFAULT_BASE_URL);
        return value == null || value.trim().isEmpty() ? ApiClient.DEFAULT_BASE_URL : value.trim();
    }

    public static String token(Context context) {
        String value = store(context).getString(KEY_TOKEN, ApiClient.DEFAULT_TOKEN);
        return value == null ? ApiClient.DEFAULT_TOKEN : value.trim();
    }

    public static void saveServer(Context context, String baseUrl, String token) {
        store(context).edit()
                .putString(KEY_BASE_URL, baseUrl == null ? "" : baseUrl.trim())
                .putString(KEY_TOKEN, token == null ? "" : token.trim())
                .apply();
    }

    public static long jobId(Context context) {
        return store(context).getLong(KEY_JOB_ID, -1L);
    }

    public static String jobTitle(Context context) {
        return store(context).getString(KEY_JOB_TITLE, "");
    }

    public static String jobCompany(Context context) {
        return store(context).getString(KEY_JOB_COMPANY, "");
    }

    public static void selectJob(Context context, long id, String title, String company) {
        store(context).edit()
                .putLong(KEY_JOB_ID, id)
                .putString(KEY_JOB_TITLE, title == null ? "" : title)
                .putString(KEY_JOB_COMPANY, company == null ? "" : company)
                .apply();
    }

    public static void clearJob(Context context) {
        store(context).edit()
                .remove(KEY_JOB_ID)
                .remove(KEY_JOB_TITLE)
                .remove(KEY_JOB_COMPANY)
                .apply();
    }
}
