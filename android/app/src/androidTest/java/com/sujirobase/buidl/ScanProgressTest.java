package com.sujirobase.buidl;

import android.graphics.Bitmap;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;
import android.widget.ProgressBar;
import androidx.test.core.app.ActivityScenario;
import androidx.test.core.app.ApplicationProvider;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import com.chaquo.python.Python;
import com.chaquo.python.PyObject;
import java.io.File;
import java.io.FileOutputStream;
import java.lang.reflect.Field;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

@RunWith(AndroidJUnit4.class)
public class ScanProgressTest {
    private View find(View v,String key){
        if(Ui.hasKey(v,key))return v;
        if(v instanceof ViewGroup)for(int i=0;i<((ViewGroup)v).getChildCount();i++){
            View child=find(((ViewGroup)v).getChildAt(i),key);if(child!=null)return child;
        }
        return null;
    }
    @Test public void etaAndUnknownTotalRemainHonest() throws Exception {
        BuidlApplication app=ApplicationProvider.getApplicationContext();
        assertTrue("Use a QA package or dedicated test user",app.getPackageName().equals("com.sujirobase.buidl.qa") || android.os.Process.myUid()>=1000000);
        long end=System.currentTimeMillis()+30000;
        while(app.model.engine==null && System.currentTimeMillis()<end)Thread.sleep(100);
        assertNotNull(app.model.engine);
        PyObject globals=Python.getInstance().getModule("builtins").callAttr("dict");
        globals.callAttr("__setitem__","engine",app.model.engine);
        PyObject builtins=Python.getInstance().getModule("builtins");
        builtins.callAttr("exec","import time\nfrom src.downloaders import PreparedThread\n"+
            "engine.state='scanning'\nengine.busy=True\n"+
            "stats=dict(page=7,page_last=12,pages=7,pages_total=12,pages_done=6,started_at=time.monotonic()-35,activity_at=time.monotonic(),page_links_done=50,page_links_total=100,links_done=350,links_total=400)\n"+
            "engine._scan_progress(PreparedThread('Teste local de 12 páginas',engine.download_dir,[],0),False,stats)\n",globals);
        try(ActivityScenario<MainActivity> screen=ActivityScenario.launch(MainActivity.class)){
            Thread.sleep(1500);
            screen.onActivity(a -> {
                View root=a.getWindow().getDecorView();
                assertTrue(((TextView)find(root,"status_download")).getText().toString().contains("Página 7 de 12"));
                TextView estimate=(TextView)find(root,"previsao_analise");
                assertTrue(estimate.isShown());assertTrue(estimate.getText().toString().contains("Restante: ~"));
                assertTrue(estimate.getText().toString().contains("término estimado"));
                assertTrue(estimate.getText().toString().contains("350 de 400"));
                try{Field f=MainActivity.class.getDeclaredField("progress");f.setAccessible(true);assertTrue(((ProgressBar)f.get(a)).getProgress()<100);}catch(Exception e){throw new RuntimeException(e);}
            });
            Bitmap screenshot=InstrumentationRegistry.getInstrumentation().getUiAutomation().takeScreenshot();
            try(FileOutputStream out=new FileOutputStream(new File(app.getFilesDir(),"qa-eta.png"))){screenshot.compress(Bitmap.CompressFormat.PNG,100,out);}screenshot.recycle();
            builtins.callAttr("exec","stats.update(pages_total=0,page_last=0)\nengine._scan_progress(engine.prepared,False,stats)\n",globals);
            Thread.sleep(1200);
            screen.onActivity(a -> {
                View root=a.getWindow().getDecorView();
                assertTrue(((TextView)find(root,"status_download")).getText().toString().contains("total ainda não confirmado"));
                assertFalse(((TextView)find(root,"previsao_analise")).getText().toString().contains("Restante: ~"));
                try{Field f=MainActivity.class.getDeclaredField("progress");f.setAccessible(true);assertTrue(((ProgressBar)f.get(a)).isIndeterminate());}catch(Exception e){throw new RuntimeException(e);}
            });
            builtins.callAttr("exec","stats.update(pages_total=12,page_last=12,activity_at=time.monotonic()-20)\nengine._scan_progress(engine.prepared,False,stats)\n",globals);
            Thread.sleep(1200);
            screen.onActivity(a -> assertTrue(((TextView)find(a.getWindow().getDecorView(),"previsao_analise")).getText().toString().contains("Aguardando resposta")));
        }finally{builtins.callAttr("exec","engine.busy=False\nengine.state='idle'\n",globals);}
    }
}
