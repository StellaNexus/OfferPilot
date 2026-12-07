package com.offerpilot.app;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 后端 HTTP 客户端：HttpURLConnection + org.json，不引入第三方库。
 * 约定：所有方法都是阻塞调用，UI 层统一用 {@link #async(Work, Callback)} 跑在后台线程。
 */
public final class ApiClient {

    public static final String DEFAULT_BASE_URL = "http://111.228.5.142/offerpilot/api/v1";
    public static final String DEFAULT_TOKEN = "offerpilot2026";

    private static final ExecutorService POOL = Executors.newFixedThreadPool(4);
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private ApiClient() {
    }

    public interface Work<T> {
        T run() throws Exception;
    }

    public interface Callback<T> {
        void onSuccess(T value);

        void onError(String message);
    }

    public static <T> void async(final Work<T> work, final Callback<T> callback) {
        POOL.execute(() -> {
            try {
                final T value = work.run();
                MAIN.post(() -> callback.onSuccess(value));
            } catch (final Exception error) {
                final String message = friendly(error);
                MAIN.post(() -> callback.onError(message));
            }
        });
    }

    public static String friendly(Exception error) {
        if (error instanceof ApiException) {
            return error.getMessage();
        }
        if (error instanceof IOException) {
            return "连不上服务器，请检查手机网络后重试";
        }
        if (error instanceof JSONException) {
            return "服务器返回内容无法解析";
        }
        String message = error.getMessage();
        return message == null || message.isEmpty() ? error.getClass().getSimpleName() : message;
    }

    public static class ApiException extends Exception {
        public final int status;

        public ApiException(int status, String message) {
            super(message);
            this.status = status;
        }
    }


    // ---------------------------------------------------------------- 流式

    public interface StreamListener {
        /** 服务端推送的阶段提示，例如「面试官正在阅读你的回答」 */
        void onStage(String message);

        /** 参考答案等字段的增量文本 */
        void onPartial(String field, String value);

        /** 最后的完整结构化结果（和 /answer 返回一致） */
        void onResult(JSONObject data);

        void onError(String message);
    }

    /**
     * 走 /answer/stream 的 SSE 接口：边收边回调，最后给完整结果。
     * 回调都在主线程；连接失败会回调 onError，调用方可以退回普通接口。
     */
    public static void streamJson(Context context, String path, JSONObject body,
                                  final StreamListener listener) {
        final String base = trimmedBase(context);
        final String token = Prefs.token(context);
        final String payload = body == null ? "{}" : body.toString();

        POOL.execute(() -> {
            HttpURLConnection conn = null;
            try {
                conn = (HttpURLConnection) new URL(base + path).openConnection();
                conn.setRequestMethod("POST");
                conn.setConnectTimeout(15000);
                conn.setReadTimeout(300000);
                conn.setRequestProperty("Accept", "text/event-stream");
                conn.setRequestProperty("Cache-Control", "no-cache");
                if (token != null && !token.trim().isEmpty()) {
                    conn.setRequestProperty("X-API-Token", token.trim());
                }
                byte[] bytes = payload.getBytes(StandardCharsets.UTF_8);
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                conn.setFixedLengthStreamingMode(bytes.length);
                try (OutputStream out = conn.getOutputStream()) {
                    out.write(bytes);
                }

                int status = conn.getResponseCode();
                if (status >= 400) {
                    String text = read(status >= 400 ? conn.getErrorStream() : null);
                    throw new ApiException(status, detailOf(text, status));
                }

                String event = null;
                StringBuilder data = new StringBuilder();
                BufferedReader reader = new BufferedReader(
                        new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8));
                String line;
                while ((line = reader.readLine()) != null) {
                    if (line.isEmpty()) {
                        if (event != null && data.length() > 0) {
                            dispatch(event, data.toString(), listener);
                        }
                        event = null;
                        data.setLength(0);
                        continue;
                    }
                    if (line.startsWith("event:")) {
                        event = line.substring(6).trim();
                    } else if (line.startsWith("data:")) {
                        if (data.length() > 0) {
                            data.append('\n');
                        }
                        data.append(line.substring(5).trim());
                    }
                }
                if (event != null && data.length() > 0) {
                    dispatch(event, data.toString(), listener);
                }
            } catch (final Exception error) {
                final String message = friendly(error);
                MAIN.post(() -> listener.onError(message));
            } finally {
                if (conn != null) {
                    conn.disconnect();
                }
            }
        });
    }

    private static void dispatch(String event, String raw, final StreamListener listener) {
        JSONObject json;
        try {
            json = new JSONObject(raw);
        } catch (JSONException error) {
            return;
        }
        switch (event) {
            case "stage": {
                final String message = json.optString("message", "");
                MAIN.post(() -> listener.onStage(message));
                break;
            }
            case "partial": {
                final String field = json.optString("field", "");
                final String value = json.optString("value", "");
                MAIN.post(() -> listener.onPartial(field, value));
                break;
            }
            case "result": {
                // 服务端直接把 AnswerOut 放在 data 里，也可能再包一层 {"data": {...}}
                JSONObject data = json.optJSONObject("data");
                if (data == null) {
                    data = json;
                }
                final JSONObject payload = data;
                MAIN.post(() -> listener.onResult(payload));
                break;
            }
            case "error": {
                final String message = json.optString("message", "生成失败");
                MAIN.post(() -> listener.onError(message));
                break;
            }
            default:
                break;
        }
    }

    private static String trimmedBase(Context context) {
        String base = Prefs.baseUrl(context).trim();
        while (base.endsWith("/")) {
            base = base.substring(0, base.length() - 1);
        }
        return base;
    }

    // ---------------------------------------------------------------- 接口

    public static JSONObject getObject(Context context, String path) throws Exception {
        return new JSONObject(request(context, "GET", path, null));
    }

    public static JSONArray getArray(Context context, String path) throws Exception {
        return new JSONArray(request(context, "GET", path, null));
    }

    public static JSONObject postObject(Context context, String path, JSONObject body) throws Exception {
        String text = request(context, "POST", path, body == null ? "{}" : body.toString());
        if (text == null || text.trim().isEmpty()) {
            return new JSONObject();
        }
        return new JSONObject(text);
    }

    public static void delete(Context context, String path) throws Exception {
        request(context, "DELETE", path, null);
    }

    // ---------------------------------------------------------------- 传输

    private static String request(Context context, String method, String path, String body)
            throws IOException, ApiException {
        String base = Prefs.baseUrl(context).trim();
        while (base.endsWith("/")) {
            base = base.substring(0, base.length() - 1);
        }
        String target = path.startsWith("http") ? path : base + path;

        HttpURLConnection conn = (HttpURLConnection) new URL(target).openConnection();
        conn.setRequestMethod(method);
        conn.setConnectTimeout(15000);
        conn.setReadTimeout(180000);
        conn.setRequestProperty("Accept", "application/json");
        String token = Prefs.token(context);
        if (token != null && !token.trim().isEmpty()) {
            conn.setRequestProperty("X-API-Token", token.trim());
        }

        if (body != null) {
            byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            conn.setFixedLengthStreamingMode(bytes.length);
            try (OutputStream out = conn.getOutputStream()) {
                out.write(bytes);
            }
        }

        int status;
        try {
            status = conn.getResponseCode();
        } catch (IOException error) {
            conn.disconnect();
            throw error;
        }

        String text = read(status >= 400 ? conn.getErrorStream() : conn.getInputStream());
        conn.disconnect();

        if (status >= 400) {
            throw new ApiException(status, detailOf(text, status));
        }
        return text;
    }

    private static String read(InputStream stream) throws IOException {
        if (stream == null) {
            return "";
        }
        StringBuilder builder = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(stream, StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) {
                builder.append(line).append('\n');
            }
        }
        return builder.toString();
    }

    private static String detailOf(String text, int status) {
        if (text != null && !text.trim().isEmpty()) {
            try {
                JSONObject json = new JSONObject(text);
                if (json.has("detail")) {
                    Object detail = json.get("detail");
                    if (detail instanceof String) {
                        return (String) detail;
                    }
                    if (detail instanceof JSONArray) {
                        JSONArray array = (JSONArray) detail;
                        if (array.length() > 0) {
                            Object first = array.get(0);
                            if (first instanceof JSONObject) {
                                String message = ((JSONObject) first).optString("msg", "");
                                if (!message.isEmpty()) {
                                    return message;
                                }
                            }
                        }
                    }
                    return String.valueOf(detail);
                }
            } catch (JSONException ignored) {
                // 非 JSON 错误页，落到下面的兜底
            }
            String trimmed = text.trim();
            if (trimmed.length() > 160) {
                trimmed = trimmed.substring(0, 160);
            }
            return "请求失败（" + status + "）：" + trimmed;
        }
        if (status == 401) {
            return "访问口令不对，请检查设置";
        }
        if (status == 429) {
            return "请求太频繁了，歇一会儿再试";
        }
        return "请求失败，状态码 " + status;
    }
}
