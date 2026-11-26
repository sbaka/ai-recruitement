<?php
if (!defined('WP_CLI')) { exit; }
$id = (int) get_option('northstar_demo_form_id');
$form = $id ? wpcf7_contact_form($id) : null;
if (!$form) {
    $form = WPCF7_ContactForm::get_template(array('title' => 'Demo job application'));
    $properties = $form->get_properties();
    $properties['form'] = file_get_contents('/demo/form-template.txt');
    $properties['additional_settings'] = "acceptance_as_validation: on\nskip_mail: on";
    $properties['messages']['mail_sent_ok'] = 'Application saved in the local WordPress inbox. You can submit again to test duplicates.';
    $form->set_properties($properties);
    $form->save();
    $id = $form->id();
    update_option('northstar_demo_form_id', $id);
}
$page_id = (int) get_option('northstar_demo_page_id');
if (!$page_id || !get_post($page_id)) {
    $page_id = wp_insert_post(array('post_type' => 'page', 'post_status' => 'publish', 'post_title' => 'Apply for a role', 'post_name' => 'apply', 'post_content' => '[contact-form-7 id="' . $id . '"]'), true);
    if (is_wp_error($page_id)) { WP_CLI::error($page_id->get_error_message()); }
    update_option('northstar_demo_page_id', $page_id);
}
update_option('show_on_front', 'page');
update_option('page_on_front', $page_id);
update_option('blog_public', 0);
update_option('permalink_structure', '');
WP_CLI::success('Demo form ' . $id . ' is ready. Existing forms and submissions were preserved.');
