package org.example.hello

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.widget.Button

class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        findViewById<Button>(R.id.open_order).setOnClickListener {
            startActivity(Intent(this, OrderActivity::class.java))
        }
        findViewById<Button>(R.id.open_about).setOnClickListener {
            startActivity(Intent(this, AboutActivity::class.java))
        }
    }
}
