package com.sujirobase.buidl;

import android.app.AlertDialog;
import android.view.View;
import android.view.ViewGroup;
import androidx.test.core.app.ActivityScenario;
import androidx.test.core.app.ApplicationProvider;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import com.chaquo.python.Python;
import com.chaquo.python.PyObject;
import java.lang.reflect.Field;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

@RunWith(AndroidJUnit4.class)
public class StartupRecoveryTest {
    private View find(View view,String key){
        if(Ui.hasKey(view,key))return view;
        if(view instanceof ViewGroup)for(int i=0;i<((ViewGroup)view).getChildCount();i++){
            View child=find(((ViewGroup)view).getChildAt(i),key);if(child!=null)return child;
        }
        return null;
    }
    @Test public void recoveryIsExplicitAndSurvivesRecreation() throws Exception {
        BuidlApplication app=ApplicationProvider.getApplicationContext();
        assertEquals("com.sujirobase.buidl.qa",app.getPackageName());
        long end=System.currentTimeMillis()+30000;
        while(app.model.engine==null && System.currentTimeMillis()<end)Thread.sleep(100);
        assertNotNull(app.model.engine);
        PyObject globals=Python.getInstance().getModule("builtins").callAttr("dict");
        globals.callAttr("__setitem__","engine",app.model.engine);
        Python.getInstance().getModule("builtins").callAttr("exec",
            "from src.downloaders import ThreadOptions, PreparedThread\n"+
            "engine.recovery.begin('https://example.invalid/startup-recovery',None,ThreadOptions(download_path=str(engine.download_dir)),True)\n"+
            "engine.recovery.save_prepared(PreparedThread('Retomada de teste',engine.download_dir,[],0),True)\n"+
            "engine.recoveries=engine.recovery.pending()\n",globals);
        end=System.currentTimeMillis()+5000;
        while(app.model.snapshot.optJSONArray("recoveries").length()==0 && System.currentTimeMillis()<end)Thread.sleep(100);
        Field field=MainActivity.class.getDeclaredField("activeRecoveryDialog");field.setAccessible(true);
        try(ActivityScenario<MainActivity> screen=ActivityScenario.launch(MainActivity.class)){
            Thread.sleep(1000);
            screen.onActivity(a -> {
                try{
                    assertNull("Startup stays unobstructed",field.get(a));
                    View resume=find(a.getWindow().getDecorView(),"retomar_tarefas");
                    assertNotNull(resume);assertTrue(resume.isShown());assertTrue(resume.isEnabled());
                    resume.performClick();
                    AlertDialog dialog=(AlertDialog)field.get(a);
                    assertNotNull(dialog);assertTrue(dialog.isShowing());
                    assertEquals("Retomada de teste",dialog.getListView().getAdapter().getItem(0));
                    dialog.dismiss();
                }catch(Exception e){throw new RuntimeException(e);}
            });
            screen.recreate();Thread.sleep(1000);
            screen.onActivity(a -> {
                try{assertNull(field.get(a));assertTrue(find(a.getWindow().getDecorView(),"retomar_tarefas").isShown());}
                catch(Exception e){throw new RuntimeException(e);}
            });
            assertEquals(1,app.model.snapshot.optJSONArray("recoveries").length());
        }
    }
}
