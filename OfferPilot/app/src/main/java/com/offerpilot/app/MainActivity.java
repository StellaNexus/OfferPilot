package com.offerpilot.app;

import android.os.Bundle;
import android.view.View;

import androidx.activity.EdgeToEdge;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import androidx.fragment.app.Fragment;
import androidx.viewpager2.widget.ViewPager2;

import com.google.android.material.tabs.TabLayout;
import com.google.android.material.tabs.TabLayoutMediator;

public class MainActivity extends AppCompatActivity {

    private ViewPager2 viewPager;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
        setContentView(R.layout.activity_main);

        applyWindowInsets();

        TabLayout tabLayout = findViewById(R.id.tab_layout);
        viewPager = findViewById(R.id.view_pager);

        MainPagerAdapter adapter = new MainPagerAdapter(this);
        viewPager.setAdapter(adapter);

        new TabLayoutMediator(tabLayout, viewPager, (tab, position) -> {
            if (position == 0) {
                tab.setText("岗位");
            } else if (position == 1) {
                tab.setText("练习");
            } else {
                tab.setText("我的");
            }
        }).attach();

        getSupportFragmentManager().addOnBackStackChangedListener(this::syncOverlayVisibility);
    }

    /** Android 15+ 强制 edge-to-edge：把根布局让出状态栏/导航栏，并用深色图标，避免白底白字。 */
    private void applyWindowInsets() {
        View root = findViewById(R.id.root_container);
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars());
            Insets ime = insets.getInsets(WindowInsetsCompat.Type.ime());
            // edge-to-edge 下软件键盘不会自己压缩窗口，必须手动把底部让出来，
            // 否则答题输入框会被键盘盖住。
            int bottom = Math.max(bars.bottom, ime.bottom);
            view.setPadding(bars.left, bars.top, bars.right, bottom);
            return insets;
        });

        WindowInsetsControllerCompat controller =
                WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView());
        controller.setAppearanceLightStatusBars(true);
        controller.setAppearanceLightNavigationBars(true);
    }

    /** 全屏浮层（练习对话、总结、添加岗位）统一走这里。 */
    public void openOverlay(Fragment fragment) {
        getSupportFragmentManager()
                .beginTransaction()
                .replace(R.id.fragment_container, fragment)
                .addToBackStack(null)
                .commit();
        syncOverlayVisibility();
    }

    public void closeOverlay() {
        getSupportFragmentManager().popBackStack();
    }

    public void selectTab(int index) {
        if (viewPager != null) {
            viewPager.setCurrentItem(index, true);
        }
    }

    private void syncOverlayVisibility() {
        boolean overlayVisible = getSupportFragmentManager().getBackStackEntryCount() > 0;
        View container = findViewById(R.id.fragment_container);
        View content = findViewById(R.id.main_content);
        if (container != null) {
            container.setVisibility(overlayVisible ? View.VISIBLE : View.GONE);
        }
        if (content != null) {
            content.setVisibility(overlayVisible ? View.GONE : View.VISIBLE);
        }
    }
}
