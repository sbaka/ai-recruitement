<?php
/**
 * Plugin Name: Local Client Application Form
 * Description: Local-only form fixture. Saves CF7 fields and CVs in WordPress. The Northstar Application Bridge plugin forwards them to the recruitment backend.
 * Version: 1.0.0
 */
if (!defined('ABSPATH')) { exit; }

function client_demo_install() {
    global $wpdb;
    require_once ABSPATH . 'wp-admin/includes/upgrade.php';
    $table = $wpdb->prefix . 'client_demo_submissions';
    dbDelta("CREATE TABLE $table (
        id bigint unsigned NOT NULL AUTO_INCREMENT,
        submission_uuid varchar(36) NOT NULL,
        form_id bigint unsigned NOT NULL,
        email varchar(254) NOT NULL,
        role_id varchar(100) NOT NULL,
        payload longtext NOT NULL,
        resume_name varchar(255) NOT NULL,
        resume_base64 longtext NOT NULL,
        saved_at datetime NOT NULL,
        PRIMARY KEY (id),
        UNIQUE KEY submission_uuid (submission_uuid)
    ) " . $wpdb->get_charset_collate() . ';');
}
register_activation_hook(__FILE__, 'client_demo_install');

function client_demo_is_form($form) {
    return $form && (int) $form->id() === (int) get_option('northstar_demo_form_id');
}

function client_demo_capture($form, &$abort, $submission) {
    if ($abort || !client_demo_is_form($form)) { return; }
    global $wpdb;
    $files = $submission->uploaded_files();
    $paths = isset($files['your-cv']) ? (array) $files['your-cv'] : array();
    $path = count($paths) === 1 ? reset($paths) : false;
    if (!$path || !is_readable($path) || filesize($path) < 1 || filesize($path) > 5 * 1024 * 1024) {
        $abort = true;
        $submission->set_response('Please attach a CV of up to 5 MB and try again.');
        return;
    }
    $content = file_get_contents($path);
    if ($content === false) {
        $abort = true;
        $submission->set_response('Your CV could not be saved. Please try again.');
        return;
    }
    $mapping = array('first_name' => 'first-name', 'last_name' => 'last-name', 'email' => 'your-email', 'role_id' => 'role-id', 'phone' => 'your-phone', 'portfolio' => 'portfolio', 'message' => 'your-message');
    $payload = array();
    foreach ($mapping as $key => $field) {
        $value = $submission->get_posted_data($field);
        // CF7 represents a single-select field as a one-item array.
        if (is_array($value) && count($value) === 1) { $value = reset($value); }
        $payload[$key] = is_scalar($value) ? (string) $value : '';
    }
    $payload['consent'] = in_array('1', array_map('strval', (array) $submission->get_posted_data('application-consent')), true);
    $payload['source'] = 'wordpress:cf7:' . $form->id();
    $uuid = wp_generate_uuid4();
    $saved = $wpdb->insert($wpdb->prefix . 'client_demo_submissions', array(
        'submission_uuid' => $uuid,
        'form_id' => $form->id(),
        'email' => $payload['email'],
        'role_id' => $payload['role_id'],
        'payload' => wp_json_encode($payload),
        'resume_name' => sanitize_file_name(basename($path)),
        'resume_base64' => base64_encode($content),
        'saved_at' => current_time('mysql', true),
    ));
    if (!$saved) {
        $abort = true;
        $submission->set_response('WordPress could not save your application. Please try again.');
        return;
    }
    $local_id = (int) $wpdb->insert_id;
    // Integration extension point. The local record already exists at this point.
    // Add your delivery/queue logic separately; this demo makes no network request.
    do_action('client_demo_application_saved', $local_id, $uuid, $payload);
}
add_action('wpcf7_before_send_mail', 'client_demo_capture', 10, 3);
add_filter('wpcf7_skip_mail', function ($skip, $form) { return client_demo_is_form($form) ? true : $skip; }, 10, 2);

add_filter('template_include', function ($template) {
    return is_page((int) get_option('northstar_demo_page_id')) ? __DIR__ . '/form-page.php' : $template;
});

add_action('admin_menu', function () {
    add_menu_page('Demo applications', 'Demo applications', 'manage_options', 'client-demo-inbox', 'client_demo_inbox', 'dashicons-clipboard', 26);
});

function client_demo_inbox() {
    if (!current_user_can('manage_options')) { wp_die('Not authorized.', '', array('response' => 403)); }
    global $wpdb;
    $table = $wpdb->prefix . 'client_demo_submissions';
    $page = max(1, isset($_GET['paged']) ? absint($_GET['paged']) : 1);
    $total = (int) $wpdb->get_var("SELECT COUNT(*) FROM $table");
    $rows = $wpdb->get_results($wpdb->prepare("SELECT id, submission_uuid, email, role_id, payload, resume_name, saved_at FROM $table ORDER BY id DESC LIMIT 20 OFFSET %d", ($page - 1) * 20));
    echo '<div class="wrap"><h1>Demo applications</h1><p>Saved in the client WordPress database. The Northstar bridge plugin also forwards each submission to the recruitment backend, which detects duplicates (same email and role). Repeat submissions are deliberately kept here.</p>';
    echo '<p><a href="' . esc_url(home_url('/')) . '">Open application form</a> · Total submissions: ' . esc_html($total) . '</p>';
    echo '<table class="widefat striped"><thead><tr><th>Local ID / source UUID</th><th>Applicant</th><th>Role</th><th>Saved (UTC)</th><th>CV</th></tr></thead><tbody>';
    foreach ($rows as $row) {
        $url = wp_nonce_url(admin_url('admin-post.php?action=client_demo_cv&id=' . $row->id), 'client_demo_cv_' . $row->id);
        echo '<tr><td>' . esc_html($row->id) . '<br><code>' . esc_html($row->submission_uuid) . '</code></td><td>' . esc_html($row->email) . '<details><summary>View form fields</summary><pre style="white-space:pre-wrap;max-width:500px">' . esc_html(wp_json_encode(json_decode($row->payload), JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES)) . '</pre></details></td><td>' . esc_html($row->role_id) . '</td><td>' . esc_html($row->saved_at) . '</td><td><a href="' . esc_url($url) . '">' . esc_html($row->resume_name) . '</a></td></tr>';
    }
    if (!$rows) { echo '<tr><td colspan="5">No applications yet. Submit the form to create one.</td></tr>'; }
    echo '</tbody></table><p>';
    if ($page > 1) { echo '<a href="' . esc_url(add_query_arg(array('page' => 'client-demo-inbox', 'paged' => $page - 1), admin_url('admin.php'))) . '">Newer submissions</a> '; }
    if ($page * 20 < $total) { echo '<a href="' . esc_url(add_query_arg(array('page' => 'client-demo-inbox', 'paged' => $page + 1), admin_url('admin.php'))) . '">Older submissions</a>'; }
    echo '</p></div>';
}

add_action('admin_post_client_demo_cv', function () {
    if (!current_user_can('manage_options')) { wp_die('Not authorized.', '', array('response' => 403)); }
    $id = isset($_GET['id']) ? absint($_GET['id']) : 0;
    check_admin_referer('client_demo_cv_' . $id);
    global $wpdb;
    $row = $wpdb->get_row($wpdb->prepare('SELECT resume_name, resume_base64 FROM ' . $wpdb->prefix . 'client_demo_submissions WHERE id=%d', $id));
    if (!$row) { wp_die('CV not found.', '', array('response' => 404)); }
    $bytes = base64_decode($row->resume_base64, true);
    if ($bytes === false) { wp_die('CV is unreadable.', '', array('response' => 500)); }
    nocache_headers();
    header('Content-Type: application/octet-stream');
    header('X-Content-Type-Options: nosniff');
    header('Content-Disposition: attachment; filename="cv-' . $id . '.' . sanitize_key(pathinfo($row->resume_name, PATHINFO_EXTENSION)) . '"');
    header('Content-Length: ' . strlen($bytes));
    echo $bytes;
    exit;
});
